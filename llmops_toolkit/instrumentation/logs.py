"""stdlib logging handler: turns log records into `log` events carrying the current trace_id."""

from __future__ import annotations

import logging
import threading
from typing import Any

from llmops_toolkit import _runtime, context
from llmops_toolkit.config import Settings

# Loggers whose records would feed back into the SDK's own transport.
_IGNORED = ("llmops_toolkit", "llmops_server", "httpx", "httpcore", "urllib3")
_STD_ATTRS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}
_MAX_MSG = 8192
_guard = threading.local()


def _level_name(levelno: int) -> str:
    if levelno <= logging.DEBUG:
        return "DEBUG"
    if levelno <= logging.INFO:
        return "INFO"
    if levelno <= logging.WARNING:
        return "WARNING"
    return "ERROR" if levelno <= logging.ERROR else "CRITICAL"


class LlmopsHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith(_IGNORED) or getattr(_guard, "busy", False):
            return
        rt = _runtime.get()
        if rt is not None and rt.ignored_loggers and record.name.startswith(rt.ignored_loggers):
            return
        _guard.busy = True
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += "\n" + (self.formatter or logging.Formatter()).formatException(
                    record.exc_info
                )
            trace_id, span_id = context.current()
            extras: dict[str, Any] = {
                k: v for k, v in record.__dict__.items() if k not in _STD_ATTRS
            }
            _runtime.emit(
                {
                    "type": "log",
                    "ts": record.created,
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "level": _level_name(record.levelno),
                    "msg": _runtime.redact_text(msg)[:_MAX_MSG],
                    "logger": record.name[:200],
                    "fields": _runtime.sanitize_attrs(extras),
                }
            )
        except Exception:  # noqa: BLE001 - logging must never break the app (no handleError spam)
            pass
        finally:
            _guard.busy = False


def install(settings: Settings) -> None:
    """Attach exactly one LlmopsHandler to the root logger (replacing any previous one)."""
    root = logging.getLogger()
    for h in [h for h in root.handlers if isinstance(h, LlmopsHandler)]:
        root.removeHandler(h)
    if not settings.url or not settings.capture_logs:
        return
    level = logging.getLevelName(settings.log_level)
    root.addHandler(LlmopsHandler(level=level if isinstance(level, int) else logging.INFO))
