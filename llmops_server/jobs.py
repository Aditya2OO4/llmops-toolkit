"""The background-job loop shared by retention, insights and alerts."""

from __future__ import annotations

import logging
import threading

from sqlalchemy import Engine

from llmops_server import locks

log = logging.getLogger("llmops_server")


class PeriodicJob:
    """Daemon thread that runs `run_round()` now and then every `interval_s` seconds (0 = off).

    A round runs under a PostgreSQL advisory lock, so with two server processes only one of them
    does it (review-1 F-017). A round that raises is logged (`failure` % error) and tried again
    after `retry_s` if set, else after the next interval. `stop()` ends the loop."""

    name = "llmops-job"
    lock_key = 0
    failure = "background job failed: %s"
    retry_s: float | None = None

    def __init__(self, engine: Engine, interval_s: float) -> None:
        self.engine, self.interval_s = engine, interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=self.name, daemon=True)

    def run_round(self) -> None:
        raise NotImplementedError

    def start(self) -> None:
        if self.interval_s > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            wait = self.interval_s
            try:
                with locks.advisory_lock(self.engine, self.lock_key) as got:
                    if got:
                        self.run_round()
            except Exception as exc:  # noqa: BLE001 - a failed round never kills the thread
                log.warning(self.failure, exc)
                if self.retry_s is not None:
                    wait = min(self.interval_s, self.retry_s)
            self._stop.wait(wait)
