"""Guard browser beacon access (docs/GUARD.md Section 1b).

A browser cannot keep a secret, so the page snippet carries a separate beacon key. It comes from
the API key (no extra setting), is accepted only on `/v1/ingest?key=` and only for `interaction`
events, so a leaked beacon key cannot read or write anything else. Per visitor the server accepts a
bounded number of reports, so a script cannot flood the table.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import Request

from llmops_toolkit.instrumentation.client_id import client_attrs

MAX_BEACON_BODY = 16_384
MAX_BEACON_EVENTS = 10
MAX_PER_MINUTE = (
    60  # one report per page view (and every 10 s while busy); a fast crawler hits this
)


def beacon_key(api_key: str) -> str:
    """Public write-only key for guard.js. Empty when the server has no API key."""
    if not api_key:
        return ""
    return hmac.new(api_key.encode(), b"llmops-beacon-v1", hashlib.sha256).hexdigest()[:24]


def key_ok(given: str | None, api_key: str) -> bool:
    expected = beacon_key(api_key)
    return bool(expected and given) and hmac.compare_digest(given.encode(), expected.encode())


def visitor(request: Request, salt: str) -> str:
    """Anonymous visitor id, same recipe as the SDK. The raw IP is used once and never stored."""
    scope = {
        "client": (request.client.host, 0) if request.client else None,
        "headers": [
            (b"user-agent", request.headers.get("user-agent", "").encode("latin-1", "ignore"))
        ],
    }
    return client_attrs(scope, salt).get("client.id", "c_000000000000")


class Limiter:
    """At most MAX_PER_MINUTE reports per visitor per minute; memory stays bounded."""

    def __init__(self) -> None:
        self._seen: dict[str, tuple[int, int]] = {}

    def allow(self, client: str, n: int, now: float | None = None) -> bool:
        minute = int((now if now is not None else time.time()) // 60)
        if len(self._seen) > 5000:
            self._seen = {k: v for k, v in self._seen.items() if v[0] == minute}
        start, used = self._seen.get(client, (minute, 0))
        if start != minute:
            start, used = minute, 0
        if used + n > MAX_PER_MINUTE:
            return False
        self._seen[client] = (start, used + n)
        return True
