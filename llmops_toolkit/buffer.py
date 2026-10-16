"""Bounded in-memory event buffer. Full buffer drops the OLDEST event, never blocks."""

from __future__ import annotations

import threading
from collections import deque
from typing import Any


class EventBuffer:
    def __init__(self, capacity: int = 10_000) -> None:
        self.capacity = max(1, capacity)
        self._items: deque[dict[str, Any]] = deque(maxlen=self.capacity)
        self._lock = threading.Lock()
        self.dropped = 0

    def put(self, event: dict[str, Any]) -> None:
        with self._lock:
            if len(self._items) == self.capacity:
                self.dropped += 1  # deque(maxlen) discards the oldest on append
            self._items.append(event)

    def drain(self, n: int) -> list[dict[str, Any]]:
        with self._lock:
            return [self._items.popleft() for _ in range(min(n, len(self._items)))]

    def __len__(self) -> int:
        return len(self._items)
