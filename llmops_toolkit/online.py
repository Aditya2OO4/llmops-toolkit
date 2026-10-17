"""Online eval: score a sample of live LLM calls off the request path.

`LLMOPS_ONLINE_EVAL_SAMPLE` (0..1) picks calls when they start; a sampled call that succeeds is
put on a bounded queue (never blocks, drops when full) and one background thread runs the
evaluators in `LLMOPS_ONLINE_EVAL_EVALUATORS` (default: relevance) on (prompt, response).
Scores are `eval` events with mode=online, the call's trace_id and case_id = the call's span_id;
judge spans/calls land in the same trace. Calls made by the evaluators are never sampled.

The worker also yields to the app: before scoring it waits (up to MAX_DEFER_S) until no HTTP
request is in flight in this process, so the judge's CPU work does not compete with requests
for the GIL. Under constant load it scores anyway after the wait.
"""

from __future__ import annotations

import atexit
import logging
import os
import queue
import random
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass

from llmops_toolkit import _runtime, context, get_settings

log = logging.getLogger("llmops_toolkit")
DRAIN_AT_EXIT_S = 2.0
MAX_DEFER_S = 0.5
_in_worker: ContextVar[bool] = ContextVar("llmops_online_worker", default=False)
_warned: set[str] = set()


@dataclass
class Job:
    trace_id: str
    span_id: str
    question: str
    response: str
    prompt_version: str | None
    latency_s: float


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(msg)


def should_sample() -> bool:
    """Called at the start of every tracked LLM call; cheap when sampling is off."""
    try:
        rate = float(get_settings().online_eval_sample)
        if rate <= 0 or _in_worker.get():
            return False
        return rate >= 1 or random.random() < rate
    except Exception:  # noqa: BLE001
        return False


def run_id(service: str, prompt_version: str | None) -> str:
    """One online run per service, prompt version and UTC day (dashboard 'Runs' rows)."""
    day = time.strftime("%Y%m%d", time.gmtime())
    return f"online-{service[:24]}-{(prompt_version or 'none')[:16]}-{day}"[:64]


class _InFlight:
    """Number of HTTP requests in progress (maintained by instrument_fastapi)."""

    def __init__(self) -> None:
        self.n = 0
        self._lock = threading.Lock()

    def enter(self) -> None:
        with self._lock:
            self.n += 1

    def exit(self) -> None:
        with self._lock:
            self.n = max(0, self.n - 1)

    def wait_idle(self, max_wait: float | None = None) -> None:
        deadline = time.monotonic() + (MAX_DEFER_S if max_wait is None else max_wait)
        while self.n > 0 and time.monotonic() < deadline:
            time.sleep(0.002)


in_flight = _InFlight()


class _Worker:
    def __init__(self) -> None:
        self.pid = -1
        self.queue: queue.Queue[Job] = queue.Queue()
        self.dropped = 0
        self._lock = threading.Lock()
        self._exit_hook = False

    def _ensure(self) -> None:
        if self.pid == os.getpid():
            return
        with self._lock:  # first use, or first use after fork(): threads do not survive fork
            if self.pid == os.getpid():
                return
            self.queue = queue.Queue(maxsize=max(1, int(get_settings().online_eval_queue_max)))
            threading.Thread(target=self._loop, name="llmops-online-eval", daemon=True).start()
            self.pid = os.getpid()
            if not self._exit_hook:
                atexit.register(self.drain)  # runs before the SDK flush (atexit is LIFO)
                self._exit_hook = True

    def submit(self, job: Job) -> None:
        try:
            self._ensure()
            self.queue.put_nowait(job)
        except queue.Full:
            self.dropped += 1
            _warn_once("full", "llmops: online eval queue full; dropping samples")
        except Exception:  # noqa: BLE001 - never raise into the host app
            pass

    def drain(self, timeout: float = DRAIN_AT_EXIT_S) -> None:
        deadline = time.monotonic() + timeout
        while self.queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.02)

    def _loop(self) -> None:
        _in_worker.set(True)
        q = self.queue
        while True:
            job = q.get()
            try:
                in_flight.wait_idle()
                score_job(job)
            except Exception as exc:  # noqa: BLE001
                _warn_once("loop", f"llmops: online eval failed: {exc}")
            finally:
                q.task_done()


def score_job(job: Job) -> None:
    from llmops_toolkit.eval.dataset import Case
    from llmops_toolkit.eval.evaluators import registry
    from llmops_toolkit.eval.evaluators.registry import Context

    settings = get_settings()
    names = [n.strip() for n in settings.online_eval_evaluators.split(",") if n.strip()]
    case = Case(job.span_id, {"question": job.question})
    ctx = Context(case, job.response, job.latency_s)
    tokens = context.attach(job.trace_id, job.span_id)  # judge spans join the original trace
    try:
        for name in names:
            if name not in registry.names():
                _warn_once("unknown:" + name, f"llmops: unknown online evaluator '{name}'")
                continue
            try:
                score = registry.get(name)(ctx)
            except Exception as exc:  # noqa: BLE001 - no gate online: skip, do not score 0
                _warn_once("err:" + name, f"llmops: online evaluator {name} failed: {exc}")
                continue
            if score is None:
                continue
            _runtime.emit(
                {
                    "type": "eval",
                    "ts": time.time(),
                    "run_id": run_id(settings.service, job.prompt_version),
                    "case_id": job.span_id,
                    "evaluator": name[:64],
                    "value": score.value,
                    "raw": score.raw,
                    "passed": score.passed,
                    "reason": score.reason,
                    "prompt_version": (job.prompt_version or "none")[:64],
                    "mode": "online",
                    "trace_id": job.trace_id,
                    "git_sha": None,
                }
            )
    finally:
        context.detach(tokens)


worker = _Worker()


def submit(job: Job) -> None:
    worker.submit(job)
