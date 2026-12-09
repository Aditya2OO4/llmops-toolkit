"""Bounded-queue background batch worker shared by the DB writer and the Loki pusher.

Bounded two ways: by row count and by an approximate byte budget (a row carries up to 32
attributes of 1 KB and a log line up to 8 KB, so a count alone does not bound memory).
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

from llmops_server import metrics

log = logging.getLogger("llmops_server")

_BASE_BYTES = 128  # container overhead of any row (tuple, dict, model)
_NUMBER_BYTES = 16


def estimate_size(value: Any, depth: int = 0) -> int:
    """Rough size in bytes of a queued row (dicts, lists, strings, pydantic models). Cheap (no
    JSON, no sys.getsizeof walk); never raises."""
    try:
        if isinstance(value, (str, bytes)):
            return len(value)
        if depth > 3:
            return _NUMBER_BYTES
        if isinstance(value, dict):
            items = value.items()
        elif isinstance(value, (list, tuple)):
            items = ((None, v) for v in value)
        elif hasattr(value, "__dict__"):  # LogEvent and the other pydantic models
            items = vars(value).items()
        else:
            return _NUMBER_BYTES
        size = _BASE_BYTES
        for key, item in items:
            size += (len(key) if isinstance(key, str) else 0) + estimate_size(item, depth + 1)
        return size
    except Exception:  # noqa: BLE001
        return 1024


class BatchWorker:
    name = "worker"
    attempts = 3  # tries for an error that is not `transient` before the batch is given up
    retry_max_s = 30.0  # longest pause between tries while the destination is down

    def __init__(
        self, max_queue: int, batch_size: int = 500, flush_s: float = 0.5, max_bytes: int = 0
    ) -> None:
        self.max_queue = max_queue
        self.max_bytes = max(0, max_bytes)  # 0 = count only
        self.batch_size = batch_size
        self.flush_s = flush_s
        self._q: queue.Queue[tuple[Any, int]] = queue.Queue(maxsize=max_queue)
        self._bytes = 0  # estimated size of what is queued plus the batch in progress
        self._bytes_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)

    def process(self, batch: list[Any]) -> None:
        raise NotImplementedError

    def is_transient(self, exc: Exception) -> bool:
        """True when the destination is unreachable: keep the batch and try again, do not drop."""
        return False

    def give_up(self, batch: list[Any], exc: Exception) -> None:
        """A batch that keeps failing for a reason other than an outage. Default: drop it."""
        self.discard(batch, exc)

    def discard(self, batch: list[Any], exc: Exception) -> None:
        self.dropped(len(batch), "error")
        log.error("%s: dropping batch of %d: %s", self.name, len(batch), exc, exc_info=exc)

    def dropped(self, n: int, reason: str) -> None:
        if n:
            metrics.rows_dropped_total.labels(self.name, reason).inc(n)

    @property
    def overloaded(self) -> bool:
        if self.max_bytes and self._bytes >= 0.9 * self.max_bytes:
            return True
        return self._q.qsize() >= 0.9 * self.max_queue

    @property
    def queued_bytes(self) -> int:
        return self._bytes

    def submit(self, item: Any) -> bool:
        """Queue one row, or drop it (newest first, like a full queue) when it does not fit.
        A row larger than the whole budget is dropped."""
        size = estimate_size(item) if self.max_bytes else 0
        with self._bytes_lock:
            if self.max_bytes and self._bytes + size > self.max_bytes:
                self.dropped(1, "queue_full")  # METRICS.md is frozen: same reason as a full queue
                return False
            try:
                self._q.put_nowait((item, size))
            except queue.Full:
                self.dropped(1, "queue_full")
                return False
            self._bytes += size
        return True

    def start(self) -> None:
        metrics.queue_depth.labels(self.name).set_function(self._q.qsize)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        """Drain what is queued, then stop."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)
        left = self._q.qsize()
        if left:
            self.dropped(left, "shutdown")
            log.error("%s: stopped with %d row(s) still queued; they are lost", self.name, left)

    def flush(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while self._q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.01)
        return self._q.unfinished_tasks == 0

    def _run(self) -> None:
        while True:
            try:
                entries = [self._q.get(timeout=self.flush_s)]
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            while len(entries) < self.batch_size:
                try:
                    entries.append(self._q.get_nowait())
                except queue.Empty:
                    break
            self._process_with_retry([item for item, _ in entries])
            # The batch counts against the budget until it is done: during an outage it is held
            # and retried, and its memory is still in use.
            with self._bytes_lock:
                self._bytes -= sum(size for _, size in entries)
            for _ in entries:
                self._q.task_done()

    def _process_with_retry(self, batch: list[Any], may_split: bool = True) -> None:
        attempt = 0
        while True:
            attempt += 1
            try:
                self.process(batch)
                if attempt > 1:
                    log.info("%s: recovered after %d attempt(s)", self.name, attempt)
                return
            except Exception as exc:  # noqa: BLE001 - the worker thread must survive
                if self._stop.is_set():  # shutting down: do not keep the process waiting
                    self.dropped(len(batch), "shutdown")
                    log.error("%s: dropping %d row(s) at shutdown: %s", self.name, len(batch), exc)
                    return
                if self.is_transient(exc):
                    # Keep the batch. The queue fills meanwhile and ingest answers 429, so the
                    # SDK holds its events and resends them instead of losing them (F-007).
                    if attempt == 1 or attempt % 10 == 0:
                        log.warning("%s: destination unavailable (%s); retrying", self.name, exc)
                    self._stop.wait(min(0.5 * 2 ** min(attempt - 1, 8), self.retry_max_s))
                    continue
                if attempt >= self.attempts:
                    (self.give_up if may_split else self.discard)(batch, exc)
                    return
                self._stop.wait(0.5 * attempt)
