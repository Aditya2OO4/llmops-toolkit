"""Requests list and request story (docs/PRODUCT_UX.md 5.3, 5.4; docs/UI_API.md).

A request is an `http_server` span. Spans and LLM calls of one trace come from the same loader
as the server-rendered trace page (llmops_server/trace_data.py); logs from the Postgres copy.
"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import Connection, func, select

from llmops_server.api_ui.models_requests import (
    RequestRow,
    RequestStory,
    StoryAi,
    StoryHeadline,
    StoryHttp,
    StoryLog,
    StoryRaw,
    StoryStep,
)
from llmops_server.api_ui.queries import dt
from llmops_server.api_ui.step_names import STEP_NAMES
from llmops_server.appmap.steps import step_for_span
from llmops_server.models import LlmCall, Span
from llmops_server.trace_data import load_trace, trace_logs
from llmops_server.ui_view import epoch, waterfall

Tab = Literal["failed", "slowest", "recent"]
S = Span.__table__.c

# Span kind -> step name (docs/PRODUCT_UX.md Section 8). `internal` uses the span name as written.
# The sentences live in step_names.py so the App map says the same thing.


def _step_id(row: dict[str, Any]) -> str | None:
    """The App map step of a span (for the story's link). None for spans the map leaves out."""
    try:
        step = step_for_span(row)
        return step.step_id if step else None
    except Exception:  # noqa: BLE001 - a link is optional; the story is not
        return None


def _http(attrs: dict[str, Any], name: str) -> tuple[str, str, int | None]:
    method = str(attrs.get("http.method") or name.split(" ", 1)[0])
    route = str(attrs.get("http.route") or (name.split(" ", 1) + [""])[1])
    status = attrs.get("http.status")
    return method, route, int(status) if status is not None else None


def request_list(
    conn: Connection,
    app: str,
    env: str,
    start: float,
    end: float,
    tab: Tab,
    route: str | None,
    limit: int,
    offset: int,
) -> tuple[list[RequestRow], str | None, int]:
    where = [S.service == app, S.env == env, S.kind == "http_server"]
    where += [S.start_ts >= dt(start), S.start_ts < dt(end)]
    if tab == "failed":
        where.append(S.status == "error")  # set by the SDK for 5xx responses
    if route:
        where.append(S.name.endswith(f" {route}", autoescape=True))  # name is "METHOD /route"
    total = int(conn.execute(select(func.count()).where(*where)).scalar_one())
    order = S.duration_ms.desc() if tab == "slowest" else S.start_ts.desc()
    stmt = (
        select(S.trace_id, S.start_ts, S.name, S.duration_ms, S.status, S.attrs)
        .where(*where)
        .order_by(order, S.trace_id)
        .offset(offset)
        .limit(limit + 1)
    )
    rows = list(conn.execute(stmt))
    more, rows = len(rows) > limit, rows[:limit]
    costs = _ai_costs(conn, [r.trace_id for r in rows])
    items = []
    for r in rows:
        method, rt, status = _http(r.attrs or {}, r.name)
        calls, cost = costs.get(r.trace_id, (0, 0.0))
        failed = r.status == "error" or (status is not None and status >= 500)
        items.append(
            RequestRow(
                trace_id=r.trace_id,
                ts=epoch(r.start_ts),
                method=method,
                route=rt,
                status=status,
                duration_ms=float(r.duration_ms),
                outcome="failed" if failed else "ok",
                ai_calls=calls,
                ai_cost_usd=round(cost, 6) if calls else None,
            )
        )
    return items, (str(offset + limit) if more else None), total


def _ai_costs(conn: Connection, trace_ids: list[str]) -> dict[str, tuple[int, float]]:
    if not trace_ids:
        return {}
    c = LlmCall.__table__.c
    stmt = (
        select(c.trace_id, func.count(), func.sum(c.cost_usd))
        .where(c.trace_id.in_(trace_ids))
        .group_by(c.trace_id)
    )
    return {t: (int(n), float(cost or 0)) for t, n, cost in conn.execute(stmt)}


def _money(usd: float) -> str:
    return f"${usd:.2f}" if usd >= 0.01 else f"${usd:.4f}".rstrip("0").rstrip(".")


def _detail(row: dict[str, Any], calls_by_span: dict[str, dict[str, Any]]) -> str:
    kind, attrs = row["kind"], row.get("attrs") or {}
    if kind == "http_server":
        method, route, _ = _http(attrs, row["name"])
        return f"{method} {route}"
    call = calls_by_span.get(row["span_id"])
    if kind == "llm" and call:
        return (
            f"{call['model']}: {call['input_tokens']:,} tokens in, "
            f"{call['output_tokens']:,} out, {_money(call['cost_usd'])}"
        )
    return "" if kind == "internal" else row["name"]


def _jsonable(span: dict[str, Any]) -> dict[str, Any]:
    keys = ("trace_id", "span_id", "parent_id", "service", "env", "name", "kind")
    out = {k: span[k] for k in keys}
    out |= {"start_ts": epoch(span["start_ts"]), "duration_ms": span["duration_ms"]}
    return out | {"status": span["status"], "attrs": span.get("attrs") or {}}


def _ai_ms_inside(rows: list[dict], root: dict) -> float:
    """AI time while the request was open: LLM spans clipped to the request and merged where they
    overlap. Online-eval judge calls join the trace after the response, so they do not count."""
    lo, hi = root["offset_ms"], root["offset_ms"] + root["duration_ms"]
    parts = sorted(
        (max(r["offset_ms"], lo), min(r["offset_ms"] + r["duration_ms"], hi))
        for r in rows
        if r["kind"] == "llm"
    )
    total, end = 0.0, lo
    for a, z in parts:
        a = max(a, end)
        if z > a:
            total, end = total + z - a, z
    return total


def story(conn: Connection, trace_id: str) -> RequestStory | None:
    spans, calls = load_trace(conn, trace_id)
    if not spans and not calls:
        return None
    rows, t0, total_ms = waterfall(spans)
    if not rows:  # LLM calls only (no spans): the calls are the whole story
        t0 = epoch(calls[0]["ts"])
        total_ms = max(sum(c["latency_ms"] for c in calls), 0.001)
    root = next((r for r in rows if r["kind"] == "http_server"), rows[0] if rows else None)
    http = None
    if root is not None and root["kind"] == "http_server":
        http = StoryHttp(
            **dict(
                zip(
                    ("method", "route", "status"),
                    _http(root.get("attrs") or {}, root["name"]),
                    strict=True,
                )
            )
        )
    by_span = {c["span_id"]: c for c in calls}
    llm_ms = sum(r["duration_ms"] for r in rows if r["kind"] == "llm")
    ai_ms = llm_ms or sum(c["latency_ms"] for c in calls)
    request_ms = total_ms
    if http is not None:  # the request's own length: a judge may extend the trace after it
        request_ms = max(float(root["duration_ms"]), 0.001)
        if llm_ms:
            ai_ms = _ai_ms_inside(rows, root)
    slowest = max(calls, key=lambda c: c["latency_ms"], default=None)
    failed = (http is not None and (http.status or 0) >= 500) or (
        root is not None and root["status"] == "error"
    )
    steps = [
        StoryStep(
            span_id=r["span_id"],
            parent_id=r.get("parent_id"),
            offset_ms=round(r["offset_ms"], 3),
            duration_ms=float(r["duration_ms"]),
            kind=r["kind"],
            label=STEP_NAMES.get(r["kind"], r["name"]),
            detail=_detail(r, by_span),
            status="error" if r["status"] == "error" else "ok",
            step_id=_step_id(r),
        )
        for r in rows
    ]
    logs = [
        StoryLog(
            ts=entry["ts"],
            offset_ms=round((entry["ts"] - t0) * 1000, 3),
            level=entry["level"],
            message=entry["msg"],
        )
        for entry in trace_logs(conn, trace_id)
    ]
    owner = root or calls[0]
    return RequestStory(
        trace_id=trace_id,
        app=owner["service"],
        env=owner["env"],
        started_at=t0,
        total_ms=round(total_ms, 3),
        outcome="failed" if failed else "ok",
        http=http,
        headline=StoryHeadline(
            ai_ms=round(ai_ms, 3),
            ai_share=round(min(ai_ms / request_ms, 1.0), 4) if request_ms else 0.0,
            model=slowest["model"] if slowest else None,
            provider=slowest["provider"] if slowest else None,
        ),
        ai=StoryAi(
            calls=len(calls),
            input_tokens=sum(c["input_tokens"] for c in calls),
            output_tokens=sum(c["output_tokens"] for c in calls),
            cost_usd=round(sum(c["cost_usd"] for c in calls), 6),
        ),
        steps=steps,
        logs=logs,
        raw=StoryRaw(spans=[_jsonable(s) for s in spans]),
    )
