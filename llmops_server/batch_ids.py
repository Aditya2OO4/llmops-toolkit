"""Remember recent batch ids so a batch the SDK resends is accepted but not stored twice.

The SDK sends the same `X-LLMOps-Batch` id on every attempt of one batch. tasks, logs and
interactions have no natural unique key, so this is what keeps a retry after a timeout from
being counted twice (review-1 F-011). It is a bounded, in-memory, best-effort memory: after a
server restart or `ttl_s` a resend would be stored again.
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict

HEADER = "x-llmops-batch"
_VALID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def clean(value: str | None) -> str | None:
    """The id from the header, or None when absent or not in the expected shape."""
    return value if value and _VALID.match(value) else None


class RecentBatches:
    def __init__(self, ttl_s: float = 600.0, max_ids: int = 20_000) -> None:
        self.ttl_s = ttl_s
        self.max_ids = max_ids
        self._lock = threading.Lock()
        self._seen: OrderedDict[tuple[str, str], tuple[float, dict]] = OrderedDict()

    def get(self, service_key: str, batch_id: str, now: float | None = None) -> dict | None:
        """The stored answer when this batch was already accepted, else None."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hit = self._seen.get((service_key, batch_id))
            if hit is None or now - hit[0] > self.ttl_s:
                return None
            return hit[1]

    def remember(
        self, service_key: str, batch_id: str, answer: dict, now: float | None = None
    ) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._seen[(service_key, batch_id)] = (now, answer)
            self._seen.move_to_end((service_key, batch_id))
            while self._seen:
                oldest = next(iter(self._seen))
                if len(self._seen) > self.max_ids or now - self._seen[oldest][0] > self.ttl_s:
                    del self._seen[oldest]
                else:
                    break
