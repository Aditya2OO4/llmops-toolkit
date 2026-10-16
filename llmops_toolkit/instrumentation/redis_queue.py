"""Poll Celery queue depth (Redis `LLEN`) and emit `queue` events.

Only the plain queue list is counted (priority-suffixed queues and unacked messages are not).
Runs in a daemon thread; Redis being down is logged once and never raised.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from llmops_toolkit import _runtime

log = logging.getLogger("llmops_toolkit")
_pollers: dict[str, QueuePoller] = {}
_lock = threading.Lock()


class QueuePoller:
    def __init__(
        self, client_factory: Callable[[], Any], queues: list[str], interval: float
    ) -> None:
        self._factory = client_factory
        self.queues = queues
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="llmops-queue-poll", daemon=True)
        self._warned = False

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def poll_once(self, client: Any) -> None:
        for queue in self.queues:
            depth = int(client.llen(queue))
            _runtime.emit({"type": "queue", "ts": time.time(), "queue": queue, "depth": depth})

    def _run(self) -> None:
        client = None
        while not self._stop.is_set():
            try:
                if client is None:
                    client = self._factory()
                self.poll_once(client)
                self._warned = False
            except Exception as exc:  # noqa: BLE001
                client = None  # reconnect next round
                if not self._warned:
                    self._warned = True
                    log.warning("llmops: queue depth poll failed (%s: %s)", type(exc).__name__, exc)
            self._stop.wait(self.interval)


def _queue_names(app: Any) -> list[str]:
    conf = app.conf
    names = [getattr(q, "name", str(q)) for q in (conf.task_queues or [])]
    return names or [conf.task_default_queue or "celery"]


def start_for_app(app: Any) -> QueuePoller | None:
    """Start one poller per broker URL (Redis brokers only)."""
    url = str(app.conf.broker_url or "")
    if not url.startswith(("redis://", "rediss://")):
        return None
    from llmops_toolkit import get_settings

    def factory() -> Any:
        import redis

        return redis.Redis.from_url(url, socket_timeout=5, socket_connect_timeout=2)

    with _lock:
        if url in _pollers:
            return _pollers[url]
        poller = QueuePoller(factory, _queue_names(app), get_settings().queue_poll_interval)
        _pollers[url] = poller
        poller.start()
        return poller
