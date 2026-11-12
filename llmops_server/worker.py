"""Bounded-queue background batch worker shared by the DB writer and the Loki pusher."""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

from llmops_server import metrics

log = logging.getLogger("llmops_server")


class BatchWorker:
    name = "worker"
    attempts = 3  # tries for an error that is not `transient` before the batch is given up
    retry_max_s = 30.0  # longest pause between tries while the destination is down

    def __init__(self, max_queue: int, batch_size: int = 500, flush_s: float = 0.5) -> None:
        self.max_queue = max_queue
        self.batch_size = batch_size
        self.flush_s = flush_s
        self._q: queue.Queue[Any] = queue.Queue(maxsize=max_queue)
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
        return self._q.qsize() >= 0.9 * self.max_queue

    def submit(self, item: Any) -> bool:
        try:
            self._q.put_nowait(item)
            return True
        except queue.Full:
            self.dropped(1, "queue_full")
            return False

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
                batch = [self._q.get(timeout=self.flush_s)]
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            while len(batch) < self.batch_size:
                try:
                    batch.append(self._q.get_nowait())
                except queue.Empty:
                    break
            self._process_with_retry(batch)
            for _ in batch:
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
