"""Auto-instrument httpx and SQLAlchemy when installed, off the caller's thread.

Importing them synchronously would blow init()'s 50 ms budget. Consequence: for a few
milliseconds after init(), calls made by very early code are not traced.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import threading

from llmops_toolkit.config import Settings

log = logging.getLogger("llmops_toolkit")
_started = False


def _run() -> None:
    for name in ("httpx", "sqlalchemy"):
        try:
            if importlib.util.find_spec(name) is None:
                continue
            importlib.import_module(f"llmops_toolkit.instrumentation.{name}").instrument()
        except Exception:  # noqa: BLE001
            log.debug("llmops: could not auto-instrument %s", name, exc_info=True)


def start(settings: Settings) -> None:
    global _started
    if _started or not settings.auto_instrument or not settings.url:
        return
    _started = True
    threading.Thread(target=_run, name="llmops-auto-instrument", daemon=True).start()
