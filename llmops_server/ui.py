"""GET /ui/traces/{trace_id}: one server-rendered page (span waterfall + logs + LLM calls).

Spans and LLM calls come from PostgreSQL; logs come from Loki (searched by trace_id, which
lives in the log line, never in a label). If Loki is down the page still renders.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select

from llmops_server.models import LlmCall, Span
from llmops_server.ui_view import attach_logs, epoch, summary, waterfall

log = logging.getLogger("llmops_server")
router = APIRouter()
_TRACE_RE = re.compile(r"^[0-9a-f]{32}$")
_LOG_WINDOW_S = 300  # search Loki this far around the trace's spans
_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),  # log lines and attrs are user content
)


def fetch_logs(
    loki_url: str, trace_id: str, start: float, end: float
) -> tuple[list[dict], str | None]:
    """Log events of one trace from Loki: (logs, error message or None)."""
    if not loki_url:
        return [], "Loki is not configured (LLMOPS_LOKI_URL)"
    params = {
        "query": f'{{service=~".+"}} |= "{trace_id}"',
        "start": str(int((start - _LOG_WINDOW_S) * 1e9)),
        "end": str(int((end + _LOG_WINDOW_S) * 1e9)),
        "limit": "1000",
        "direction": "forward",
    }
    try:
        resp = httpx.get(
            f"{loki_url.rstrip('/')}/loki/api/v1/query_range", params=params, timeout=5
        )
        resp.raise_for_status()
        streams = resp.json()["data"]["result"]
    except Exception as exc:  # noqa: BLE001 - the page must render without logs
        log.warning("trace page: Loki query failed (%s)", exc)
        return [], f"Logs unavailable: Loki query failed ({type(exc).__name__})"
    logs = []
    for stream in streams:
        labels = stream.get("stream", {})
        for ts_ns, line in stream.get("values", []):
            try:
                body = json.loads(line)
            except ValueError:
                continue
            if body.get("trace_id") != trace_id:  # |= is a substring match; be exact
                continue
            logs.append(
                {
                    "ts": int(ts_ns) / 1e9,
                    "level": labels.get("level", ""),
                    "service": labels.get("service", ""),
                    "logger": body.get("logger", ""),
                    "msg": body.get("msg", ""),
                    "span_id": body.get("span_id"),
                    "fields": body.get("fields") or {},
                }
            )
    return logs, None


def _page(template: str, status: int, **ctx: Any) -> HTMLResponse:
    return HTMLResponse(_env.get_template(template).render(**ctx), status_code=status)


@router.get("/ui/traces/{trace_id}", response_class=HTMLResponse)
def trace_page(trace_id: str, request: Request) -> HTMLResponse:
    trace_id = trace_id.strip().lower()
    if not _TRACE_RE.match(trace_id):
        return _page(
            "not_found.html", 400, trace_id=trace_id, reason="not a 32-character hex trace id"
        )
    state = request.app.state
    with state.engine.connect() as conn:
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
    if not spans and not llm_calls:
        return _page(
            "not_found.html", 404, trace_id=trace_id, reason="no spans or LLM calls stored"
        )

    rows, t0, total_ms = waterfall(spans)
    times = [epoch(c["ts"]) for c in llm_calls] + ([t0, t0 + total_ms / 1000] if rows else [])
    start, end = min(times), max(times)
    logs, logs_error = fetch_logs(state.settings.loki_url, trace_id, start, end)
    for call in llm_calls:
        call["offset_ms"] = (epoch(call["ts"]) - t0) * 1000 if rows else 0.0
    return _page(
        "trace.html",
        200,
        trace_id=trace_id,
        rows=rows,
        llm_calls=llm_calls,
        logs=attach_logs(logs, rows, t0 or start),
        logs_error=logs_error,
        summary=summary(rows, llm_calls, total_ms),
        started=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(t0 or start)),
    )
