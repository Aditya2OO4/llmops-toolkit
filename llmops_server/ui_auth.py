"""Sign-in for the screens: one shared password per server (owner decision 2026-12-15).

`llmops password` stores only a scrypt hash in LLMOPS_UI_PASSWORD_HASH. With it set, every caller,
local or not, signs in before the screens, the UI API, the trace page, the API docs or /metrics
answer; ingest (`/v1/*` with the API key), `/healthz` and `/guard.js` stay as they are. Without it
nothing changes: the screens answer loopback callers only (local_only, D4).

The session is a signed cookie (no server-side store): the time it was issued plus an HMAC keyed by
the password hash, so changing the password signs everyone out.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

COOKIE = "llmops_session"
MIN_LENGTH = 12
# scrypt cost: about 32 MB and well under a second per check on a small server.
N, R, P = 2**15, 8, 1
MAXMEM = 64 * 1024 * 1024
PREFIX = "scrypt"  # stored as scrypt:N:R:P:salt:hash (no `$`: docker compose reads .env)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=MAXMEM)
    return f"{PREFIX}:{N}:{R}:{P}:{_b64(salt)}:{_b64(digest)}"


def valid_hash(stored: str) -> bool:
    parts = stored.split(":")
    return len(parts) == 6 and parts[0] == PREFIX and all(p.isdigit() for p in parts[1:4])


def verify_password(password: str, stored: str) -> bool:
    if not valid_hash(stored):
        return False
    _, n, r, p, salt, digest = stored.split(":")
    try:
        expected = _unb64(digest)
        got = hashlib.scrypt(
            password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), maxmem=MAXMEM,
            dklen=len(expected),
        )  # fmt: skip
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(got, expected)


def _session_key(stored: str) -> bytes:
    return hashlib.sha256(b"llmops-ui-session\0" + stored.encode()).digest()


def make_session(stored: str, now: float) -> str:
    issued = str(int(now))
    mac = hmac.new(_session_key(stored), issued.encode(), hashlib.sha256).digest()
    return f"{issued}.{_b64(mac)}"


def session_ok(cookie: str | None, stored: str, now: float, max_age_s: float) -> bool:
    if not cookie or not valid_hash(stored):
        return False
    issued, _, mac = cookie.partition(".")
    if not issued.isdigit():
        return False
    expected = hmac.new(_session_key(stored), issued.encode(), hashlib.sha256).digest()
    try:
        if not hmac.compare_digest(_unb64(mac), expected):
            return False
    except ValueError:
        return False
    age = now - int(issued)
    return -60 <= age <= max_age_s  # a little clock skew is fine; a cookie from the future is not


class Attempts:
    """Failed sign-ins per caller and in total within a sliding minute; over either, wait."""

    def __init__(self, per_caller: int = 5, total: int = 30, window_s: float = 60) -> None:
        self.per_caller, self.total, self.window_s = per_caller, total, window_s
        self._by_caller: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window_s:
            q.popleft()

    def blocked(self, caller: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            mine = self._by_caller.get(caller, deque())
            self._trim(mine, now)
            self._trim(self._all, now)
            return len(mine) >= self.per_caller or len(self._all) >= self.total

    def failed(self, caller: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._by_caller) > 10_000:  # bounded: forget the oldest callers first
                self._by_caller.pop(next(iter(self._by_caller)))
            self._by_caller.setdefault(caller, deque()).append(now)
            self._all.append(now)
