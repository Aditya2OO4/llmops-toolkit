"""Loading one trace from PostgreSQL. Shared by the server-rendered trace page (/ui/traces) and
the product UI's request story (/api/v1/requests/{trace_id}), so both read the same rows."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import Connection, select

from llmops_server.models import LlmCall, Span
from llmops_server.models_ui import logs as logs_table
from llmops_server.ui_view import epoch

TRACE_RE = re.compile(r"^[0-9a-f]{32}$")


def load_trace(
    conn: Connection, trace_id: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(spans, LLM calls ordered by time) of one trace; both empty when it is unknown."""
    spans = [
        dict(r._mapping)
        for r in conn.execute(select(Span.__table__).where(Span.trace_id == trace_id))
    ]
    llm_calls = [
        dict(r._mapping)
        for r in conn.execute(
            select(LlmCall.__table__).where(LlmCall.trace_id == trace_id).order_by(LlmCall.ts)
        )
    ]
    return spans, llm_calls


def trace_logs(conn: Connection, trace_id: str) -> list[dict[str, Any]]:
    """Log lines of one trace from the Postgres logs copy (7-day retention), oldest first."""
    c = logs_table.c
    stmt = (
        select(c.ts, c.level, c.msg, c.span_id).where(c.trace_id == trace_id).order_by(c.ts, c.id)
    )
    return [
        {"ts": epoch(ts), "level": level, "msg": msg, "span_id": span_id}
        for ts, level, msg, span_id in conn.execute(stmt)
    ]
