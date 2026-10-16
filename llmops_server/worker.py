"""Bounded-queue background batch worker shared by the DB writer and the Loki pusher."""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

log = logging.getLogger("llmops_server")


class BatchWorker:
    name = "worker"
    attempts = 3

    def __init__(self, max_queue: int, batch_size: int = 500, flush_s: float = 0.5) -> None:
        self.max_queue = max_queue
        self.batch_size = batch_size
        self.flush_s = flush_s
        self._q: queue.Queue[Any] = queue.Queue(maxsize=max_queue)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)

    def process(self, batch: list[Any]) -> None:
        raise NotImplementedError

    @property
    def overloaded(self) -> bool:
        return self._q.qsize() >= 0.9 * self.max_queue

    def submit(self, item: Any) -> bool:
        try:
            self._q.put_nowait(item)
            return True
        except queue.Full:
            return False

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        """Drain what is queued, then stop."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)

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

    def _process_with_retry(self, batch: list[Any]) -> None:
        for attempt in range(1, self.attempts + 1):
            try:
                self.process(batch)
                return
            except Exception:  # noqa: BLE001 - the worker thread must survive
                if attempt == self.attempts or self._stop.is_set():
                    log.exception(
                        "%s: dropping batch of %d after %d attempt(s)",
                        self.name,
                        len(batch),
                        attempt,
                    )
                    return
                time.sleep(0.5 * attempt)
