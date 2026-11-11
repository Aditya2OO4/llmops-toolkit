"""Guard browser beacon access (docs/GUARD.md Section 1b).

A browser cannot keep a secret, so the page snippet carries a separate beacon key: its own random
setting LLMOPS_BEACON_KEY (written by `llmops up` or `llmops server`), not derived from the API key,
so publishing it reveals nothing about the API key and it can be rotated on its own (review-1
F-010). It is accepted only on `/v1/ingest?key=` and only for `interaction` events, so a leaked
beacon key cannot read or write anything else.

Limits (review-1 F-003), checked before anything reaches the shared writer queue: per IP prefix per
minute (the sender picks the User-Agent, so it is not part of this key), for all beacon traffic
together per minute, and per service per UTC day. Report times are clamped to now +/- MAX_SKEW_S.
Counters live in memory (they restart with the server).

Beacon reports are unauthenticated by nature (review-1 F-016): they are accepted only for apps that
already sent events with the API key, `page` must be a plain path, and they never add entries to
the `llmops doctor` list.
"""

from __future__ import annotations

import hmac
import re
import threading
import time
from collections.abc import Iterable

from fastapi import Request

from llmops_server.config import ServerSettings
from llmops_toolkit.instrumentation.client_id import client_attrs

MAX_BEACON_BODY = 16_384
MAX_BEACON_EVENTS = 10
MAX_PER_MINUTE = 60  # default per IP prefix: one report per page view, every 10 s while busy
MAX_SKEW_S = 300  # a browser report describes the last seconds; older or future times are clamped
MAX_KNOWN_APPS = 10_000
# What guard.js sends: "/" and path segments, ids replaced by ":id". No scheme, host, space, "//".
_PAGE = re.compile(r"^/[A-Za-z0-9\-._~:/%+]*$")


MIN_KEY_LEN = 16


def public_key(settings: ServerSettings) -> str:
    """The beacon key in use, or "" (beacon off): unset, too short, the API key, or no API key."""
    k = settings.beacon_key
    if not settings.api_key or len(k) < MIN_KEY_LEN or k == settings.api_key:
        return ""
    return k


def key_ok(given: str | None, expected: str) -> bool:
    return bool(expected and given) and hmac.compare_digest(given.encode(), expected.encode())


def prefix_key(request: Request, salt: str) -> str:
    """Rate-limit key: a hash of the IP prefix alone. Kept in memory for one minute only."""
    scope = {"client": (request.client.host, 0) if request.client else None, "headers": []}
    return client_attrs(scope, salt).get("client.id", "c_000000000000")


def page_ok(page: str) -> bool:
    return bool(_PAGE.fullmatch(page)) and "//" not in page


class KnownApps:
    """Services that sent events with the API key (from the database at start, then from ingest)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._names: set[str] = set()

    def add(self, names: Iterable[str]) -> None:
        with self._lock:
            for name in names:
                if len(self._names) >= MAX_KNOWN_APPS:
                    return
                self._names.add(name)

    def __contains__(self, name: object) -> bool:
        return name in self._names


def clamp_ts(ts: float, now: float) -> float:
    return min(max(ts, now - MAX_SKEW_S), now + MAX_SKEW_S)


def origin_ok(origin: str | None, allowed: str) -> bool:
    """True when no allow-list is set, or the request's Origin is on it."""
    names = {o.strip().rstrip("/") for o in allowed.split(",") if o.strip()}
    return not names or (origin or "").rstrip("/") in names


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
    """At most `limit` events per key per minute. The table is emptied when the minute changes."""

    def __init__(self, limit: int = MAX_PER_MINUTE) -> None:
        self.limit = limit
        self._minute = -1
        self._seen: dict[str, int] = {}

    @property
    def size(self) -> int:
        return len(self._seen)

    def allow(self, key: str, n: int, now: float | None = None) -> bool:
        minute = int((now if now is not None else time.time()) // 60)
        if minute != self._minute:
            self._minute, self._seen = minute, {}
        used = self._seen.get(key, 0)
        if used + n > self.limit:
            return False
        self._seen[key] = used + n
        return True


class Budget:
    """All beacon traffic together per minute, and stored rows per service per UTC day."""

    def __init__(self, per_minute: int, per_service_day: int) -> None:
        self.per_minute, self.per_service_day = per_minute, per_service_day
        self._minute, self._minute_used = -1, 0
        self._day, self._service_used = -1, {}

    def allow_minute(self, n: int, now: float) -> bool:
        minute = int(now // 60)
        if minute != self._minute:
            self._minute, self._minute_used = minute, 0
        if self._minute_used + n > self.per_minute:
            return False
        self._minute_used += n
        return True

    def take_row(self, service: str, now: float) -> bool:
        day = int(now // 86_400)
        if day != self._day:
            self._day, self._service_used = day, {}
        used = self._service_used.get(service, 0)
        if used >= self.per_service_day:
            return False
        self._service_used[service] = used + 1
        return True
