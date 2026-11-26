"""Bounded in-memory event buffer. A full buffer drops the OLDEST events, never blocks.

Bounded two ways: by event count and by an approximate byte budget (events carry up to
32 attributes of 1 KB, so a count alone does not bound memory).
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Any

_BASE_BYTES = 256  # fixed fields of any event (ids, timestamps, names)
_NUMBER_BYTES = 16


def estimate_size(event: dict[str, Any]) -> int:
    """Rough size in bytes of an event once sent. Cheap (no JSON); never raises."""
    try:
        size = _BASE_BYTES
        for value in event.values():
            if isinstance(value, str):
                size += len(value)
            elif isinstance(value, dict):  # attrs / fields
                for key, item in value.items():
                    size += len(str(key)) + (len(item) if isinstance(item, str) else _NUMBER_BYTES)
            else:
                size += _NUMBER_BYTES
        return size
    except Exception:  # noqa: BLE001
        return 1024


class EventBuffer:
    def __init__(self, capacity: int = 10_000, max_bytes: int = 0) -> None:
        self.capacity = max(1, capacity)
        self.max_bytes = max(0, max_bytes)  # 0 = no byte budget
        self._items: deque[tuple[dict[str, Any], int]] = deque()
        self._bytes = 0
        self._lock = threading.Lock()
        self.dropped = 0

    def put(self, event: dict[str, Any]) -> None:
        size = estimate_size(event) if self.max_bytes else 0
        with self._lock:
            if self.max_bytes and size > self.max_bytes:
                self.dropped += 1  # one event bigger than the whole budget
                return
            self._items.append((event, size))
            self._bytes += size
            while len(self._items) > self.capacity or (
                self.max_bytes and self._bytes > self.max_bytes
            ):
                _, old_size = self._items.popleft()
                self._bytes -= old_size
                self.dropped += 1

    def drain(self, n: int) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for _ in range(min(n, len(self._items))):
                event, size = self._items.popleft()
                self._bytes -= size
                out.append(event)
            return out

    @property
    def size_bytes(self) -> int:
        """Approximate bytes queued (0 when the byte budget is off)."""
        return self._bytes

    def __len__(self) -> int:
        return len(self._items)
