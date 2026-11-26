"""SQLAlchemy statements become `db` leaf spans (only inside an active trace).

Statement text is only recorded when LLMOPS_CAPTURE_CONTENT=true (inline literals could
contain user data); otherwise just the operation (SELECT, INSERT, ...) and the dialect.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

from llmops_toolkit.spans import LeafSpan

_patched = False
_ATTR = "_llmops_leaf"


def _operation(statement: str | None) -> str:
    words = (statement or "").split(None, 1)
    return words[0].upper()[:20] if words else "SQL"


def _capture() -> bool:
    from llmops_toolkit import get_settings

    return bool(get_settings().capture_content)


def _before(
    conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
) -> None:
    try:
        if context is not None:
            setattr(context, _ATTR, LeafSpan("db"))
    except Exception:  # noqa: BLE001
        pass


def _after(
    conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
) -> None:
    try:
        leaf = getattr(context, _ATTR, None)
        if leaf is None:
            return
        attrs: dict[str, Any] = {
            "db.system": conn.dialect.name,
            "db.operation": _operation(statement),
        }
        if _capture():
            from llmops_toolkit import _runtime

            attrs["db.statement"] = _runtime.redact_content(statement, 500)
        leaf.end(_operation(statement), "ok", attrs)
    except Exception:  # noqa: BLE001
        pass


def _error(exception_context: Any) -> None:
    try:
        leaf = getattr(exception_context.execution_context, _ATTR, None)
        if leaf is None:
            return
        op = _operation(exception_context.statement)
        err = type(exception_context.original_exception).__name__
        leaf.end(op, "error", {"db.operation": op, "error.type": err})
    except Exception:  # noqa: BLE001
        pass


def instrument() -> None:
    global _patched
    if _patched:
        return
    _patched = True
    event.listen(Engine, "before_cursor_execute", _before)
    event.listen(Engine, "after_cursor_execute", _after)
    event.listen(Engine, "handle_error", _error)
