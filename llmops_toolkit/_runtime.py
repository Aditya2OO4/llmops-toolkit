"""Process-wide SDK runtime: buffer + transport. Internal; the public API is in __init__."""

from __future__ import annotations

import atexit
import math
import os
from typing import Any

from llmops_toolkit import codeloc, redact
from llmops_toolkit.buffer import EventBuffer
from llmops_toolkit.config import Settings
from llmops_toolkit.transport import Transport

SPAN_KINDS = {"http_server", "http_client", "db", "redis", "task", "llm", "internal"}
_runtime: Runtime | None = None
_atexit_registered = False
# Exit flush budget. Short scripts need it: the sender thread may still be importing httpx
# (lazy, to keep init() fast) when the process exits. Returns as soon as the buffer is sent.
SHUTDOWN_TIMEOUT_S = 5.0


class Runtime:
    def __init__(self, settings: Settings, client: Any = None) -> None:
        from llmops_toolkit import __version__

        self.settings = settings
        self.client = client
        self.buffer = EventBuffer(settings.queue_max, settings.queue_max_bytes)
        self.redactors = redact.compile_patterns(list(settings.redact_patterns))
        self.ignored_loggers = tuple(
            n.strip() for n in settings.log_ignore_loggers.split(",") if n.strip()
        )
        self.transport = Transport(
            settings.url, settings.api_key, self.buffer, client=client, sdk_version=__version__
        )
        self.transport.start()

    def emit(self, event: dict[str, Any]) -> None:
        event["service"] = self.settings.service
        event["env"] = self.settings.env
        self.buffer.put(event)
        if len(self.buffer) >= self.transport.batch_size:
            self.transport.wake()


def start(settings: Settings, client: Any = None) -> None:
    """(Re)start the runtime. An empty LLMOPS_URL disables sending."""
    global _runtime, _atexit_registered
    shutdown(wait=False)  # a second init() must not block its caller for the old sender's flush
    codeloc.configure(settings.code_location)  # project root = the working directory now
    if not settings.url:
        return
    _runtime = Runtime(settings, client)
    if not _atexit_registered:
        atexit.register(shutdown)
        _atexit_registered = True


def _after_fork_in_child() -> None:
    """Threads do not survive fork(): give the child a fresh buffer, lock and sender thread.

    Without this a prefork worker (Celery, gunicorn) would queue events and never send them.
    """
    global _runtime
    old = _runtime
    if old is None:
        return
    try:
        _runtime = Runtime(old.settings, old.client)
    except Exception:  # noqa: BLE001
        _runtime = None


if hasattr(os, "register_at_fork"):  # not available on Windows (no fork there either)
    os.register_at_fork(after_in_child=_after_fork_in_child)


def shutdown(timeout: float = SHUTDOWN_TIMEOUT_S, wait: bool = True) -> None:
    global _runtime
    rt, _runtime = _runtime, None
    if rt is not None:
        rt.transport.shutdown(timeout, wait)


def get() -> Runtime | None:
    return _runtime


def emit(event: dict[str, Any]) -> None:
    """Queue one event. Never raises, never blocks; a no-op before init()."""
    try:
        rt = _runtime
        if rt is not None:
            rt.emit(event)
    except Exception:  # noqa: BLE001
        pass


def redact_text(text: str) -> str:
    """Apply the user's LLMOPS_REDACT_PATTERNS (no-op before init or without patterns)."""
    rt = _runtime
    return redact.apply(rt.redactors, text) if rt is not None and rt.redactors else text


def redact_content(text: str, limit: int | None = 4096) -> str:
    """Redact captured prompt/response/SQL text: built-in patterns (unless turned off) + the user's.

    Cut to `limit` first so the work stays bounded; the attribute is cut to 1 KB afterwards,
    so nothing that straddles the cut is ever sent.
    """
    rt = _runtime
    if limit is not None:
        text = text[:limit]
    if rt is None or rt.settings.redact_builtin:
        text = redact.apply_builtin(text)
    return redact.apply(rt.redactors, text) if rt is not None and rt.redactors else text


def sanitize_attrs(attrs: dict[str, Any] | None) -> dict[str, Any]:
    """Coerce to the contract: <=32 keys, values str(<=1024) | finite number | bool."""
    out: dict[str, Any] = {}
    for key, val in list((attrs or {}).items())[:32]:
        if isinstance(val, bool) or (isinstance(val, (int, float)) and math.isfinite(val)):
            out[str(key)] = val
        elif isinstance(val, (int, float)):
            continue
        else:
            out[str(key)] = redact_text(str(val))[:1024]
    return out
