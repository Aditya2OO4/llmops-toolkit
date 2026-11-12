"""`instrument_celery(app)`: trace propagation through task headers, task spans and task events.

Producer: `before_task_publish` injects `x-llmops-trace` and `after_task_publish` emits a
`publish <task>` span. Worker: `task_prerun`/`task_postrun` continue that trace with a
`task <name>` span (so DB/HTTP spans inside the task nest under it) and emit `task` events.
Celery is imported lazily so `import llmops_toolkit` never needs it.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from llmops_toolkit import _runtime, codeloc, context
from llmops_toolkit.spans import Span

log = logging.getLogger("llmops_toolkit")
HEADER = context.HEADER
_STATES = {"SUCCESS": "success", "FAILURE": "failure", "RETRY": "retry"}
_MAX_PENDING = 1000

_lock = threading.Lock()
_connected = False
_publishing: dict[str, _Publish] = {}  # task id -> publish span awaiting after_task_publish
_running: dict[str, _Run] = {}  # task id -> running task state


class _Publish:
    """Producer-side span. Deliberately not attached to the context: if the broker is down and
    after_task_publish never fires, nothing is left dangling for the caller."""

    def __init__(self, task: str, queue: str | None) -> None:
        trace_id, parent = context.current()
        self.trace_id = trace_id or context.new_trace_id()
        self.parent_id = parent if trace_id else None
        self.span_id = context.new_span_id()
        self.task, self.queue = task, queue
        self.start_ts, self.t0 = time.time(), time.perf_counter()

    def header(self) -> str:
        return f"{self.trace_id}-{self.span_id}"

    def emit(self) -> None:
        _runtime.emit(
            {
                "type": "span",
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "parent_id": self.parent_id,
                "name": f"publish {self.task}"[:200],
                "kind": "task",
                "start_ts": self.start_ts,
                "duration_ms": (time.perf_counter() - self.t0) * 1000,
                "status": "ok",
                "attrs": _runtime.sanitize_attrs(
                    {"celery.task": self.task, "messaging.queue": self.queue or ""}
                ),
            }
        )


class _Run:
    def __init__(self, span: Span, remote: context.Tokens | None) -> None:
        self.span, self.remote = span, remote
        self.t0 = time.perf_counter()


def _header_of(request: Any) -> str | None:
    value = getattr(request, HEADER, None)
    if value is None:  # eager mode keeps custom headers in request.headers
        value = (getattr(request, "headers", None) or {}).get(HEADER)
    return value if isinstance(value, str) else None


def _queue_of(request: Any) -> str | None:
    info = getattr(request, "delivery_info", None) or {}
    q = info.get("routing_key") if isinstance(info, dict) else None
    return q if isinstance(q, str) else None


def _task_event(task: Any, state: str, trace_id: str, duration_ms: float | None) -> None:
    req = task.request
    _runtime.emit(
        {
            "type": "task",
            "ts": time.time(),
            "task": str(task.name)[:200],
            "state": state,
            "duration_ms": duration_ms,
            "retries": int(getattr(req, "retries", 0) or 0),
            "queue": _queue_of(req),
            "trace_id": trace_id,
        }
    )


# ---- producer ---------------------------------------------------------------
def _before_publish(
    sender: Any = None, headers: Any = None, routing_key: Any = None, **_: Any
) -> None:
    try:
        if headers is None or _runtime.get() is None:
            return
        pub = _Publish(str(sender), routing_key if isinstance(routing_key, str) else None)
        headers[HEADER] = pub.header()
        with _lock:
            if len(_publishing) >= _MAX_PENDING:  # broker failures never reach after_publish
                _publishing.pop(next(iter(_publishing)))
            _publishing[str(headers.get("id"))] = pub
    except Exception:  # noqa: BLE001
        pass


def _after_publish(sender: Any = None, headers: Any = None, **_: Any) -> None:
    try:
        with _lock:
            pub = _publishing.pop(str((headers or {}).get("id")), None)
        if pub is not None:
            pub.emit()
    except Exception:  # noqa: BLE001
        pass


# ---- worker -----------------------------------------------------------------
def _prerun(task_id: Any = None, task: Any = None, **_: Any) -> None:
    try:
        if task is None or _runtime.get() is None:
            return
        remote_ctx = context.parse_header(_header_of(task.request))
        remote = context.attach(*remote_ctx) if remote_ctx else None
        attrs = {"celery.task": task.name, "celery.id": str(task_id)}
        attrs = codeloc.merge(attrs, codeloc.function_attrs(getattr(task, "run", None)))
        sp = Span(f"task {task.name}", "task", attrs).__enter__()
        _running[str(task_id)] = _Run(sp, remote)
        _task_event(task, "started", sp.trace_id, None)
    except Exception:  # noqa: BLE001
        pass


def _postrun(
    task_id: Any = None, task: Any = None, retval: Any = None, state: Any = None, **_: Any
) -> None:
    run = _running.pop(str(task_id), None)
    if run is None:
        return
    try:
        sp = run.span
        final = _STATES.get(str(state))
        duration_ms = (time.perf_counter() - run.t0) * 1000
        if final == "failure":
            sp.status_error = True
            if isinstance(retval, BaseException):
                sp.attrs["error.type"] = type(retval).__name__
        sp.attrs["celery.state"] = str(state)
        sp.__exit__(None, None, None)
        if final is not None:
            _task_event(task, final, sp.trace_id, duration_ms if final != "retry" else None)
    except Exception:  # noqa: BLE001
        pass
    finally:
        if run.remote is not None:
            try:
                context.detach(run.remote)
            except Exception:  # noqa: BLE001
                pass


def _worker_process_shutdown(**_: Any) -> None:
    _runtime.shutdown()  # prefork children exit via os._exit: atexit never runs there


def instrument_celery(celery_app: Any, poll_queues: bool = True) -> None:
    """Instrument Celery producer and worker side. Never raises; safe to call twice.

    Celery signals are process-global, so this affects every Celery app in the process.
    With a Redis broker it also polls queue depth (see redis_queue.py).
    """
    global _connected
    try:
        if getattr(celery_app, "_llmops_instrumented", False):
            return
        from celery import signals

        with _lock:
            if not _connected:
                for sig, fn in (
                    (signals.before_task_publish, _before_publish),
                    (signals.after_task_publish, _after_publish),
                    (signals.task_prerun, _prerun),
                    (signals.task_postrun, _postrun),
                    (signals.worker_process_shutdown, _worker_process_shutdown),
                ):
                    sig.connect(fn, weak=False, dispatch_uid=f"llmops-{fn.__name__}")
                _connected = True
        celery_app._llmops_instrumented = True
        if poll_queues:
            from llmops_toolkit.instrumentation import redis_queue

            redis_queue.start_for_app(celery_app)
    except Exception as exc:  # noqa: BLE001 - FR1
        try:
            log.warning("llmops: could not instrument celery (%s)", exc)
        except Exception:  # noqa: BLE001
            pass
