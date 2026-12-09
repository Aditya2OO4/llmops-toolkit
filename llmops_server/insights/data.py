"""Queries the rules need (PostgreSQL or SQLite). Times in and out are epoch seconds."""

from __future__ import annotations

from sqlalchemy import Connection, and_, case, func, or_, select

from llmops_server.api_ui.queries import dt
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span
from llmops_server.models_ui import logs, minute_rollups, route_rollups
from llmops_server.ui_view import epoch, time_inside

Windows = list[tuple[float, float]]
M, R = minute_rollups.c, route_rollups.c


def _in(col, windows: Windows):
    return or_(*(and_(col >= dt(lo), col < dt(hi)) for lo, hi in windows))


def minute_sums(
    conn: Connection, app: str, env: str, windows: Windows, cols: list[str]
) -> tuple[dict[str, float], int]:
    """Column sums over the windows, and how many of the windows had any events."""
    total = dict.fromkeys(cols, 0.0)
    with_data = 0
    for lo, hi in windows:
        stmt = select(func.sum(M.events), *(func.coalesce(func.sum(M[c]), 0) for c in cols)).where(
            M.service == app, M.env == env, M.bucket_ts >= dt(lo), M.bucket_ts < dt(hi)
        )
        events, *values = conn.execute(stmt).one()
        if events:
            with_data += 1
        for c, v in zip(cols, values, strict=True):
            total[c] += float(v)
    return total, with_data


def route_sums(
    conn: Connection, app: str, env: str, windows: Windows, cols: list[str]
) -> dict[str, dict[str, float]]:
    """Per-route sums (methods added together) over the windows."""
    stmt = (
        select(R.route, *(func.sum(R[c]) for c in cols))
        .where(R.service == app, R.env == env, _in(R.bucket_ts, windows))
        .group_by(R.route)
    )
    return {
        route: {c: float(v or 0) for c, v in zip(cols, values, strict=True)}
        for route, *values in conn.execute(stmt)
    }


def llm_errors(conn: Connection, app: str, env: str, start: float, end: float) -> dict[str, int]:
    """{"calls": n, "<error kind>": n, ...} for AI calls in [start, end)."""
    c = LlmCall.__table__.c
    where = (c.service == app, c.env == env, c.ts >= dt(start), c.ts < dt(end))
    stmt = select(c.error, func.count()).where(*where).group_by(c.error)
    out: dict[str, int] = {"calls": 0}
    for error, n in conn.execute(stmt):
        out["calls"] += int(n)
        if error:
            out[error] = out.get(error, 0) + int(n)
    return out


def input_tokens(conn: Connection, app: str, env: str, start: float, end: float):
    """(calls, average input tokens per call) in [start, end)."""
    c = LlmCall.__table__.c
    stmt = select(func.count(), func.avg(c.input_tokens)).where(
        c.service == app, c.env == env, c.ts >= dt(start), c.ts < dt(end)
    )
    calls, avg = conn.execute(stmt).one()
    return int(calls or 0), float(avg or 0)


def slowest_requests(conn: Connection, app: str, env: str, start: float, end: float, share: float):
    """(requests in window, [(trace_id, duration_ms)] of the slowest `share` of them)."""
    c = Span.__table__.c
    where = (
        c.service == app,
        c.env == env,
        c.kind == "http_server",
        c.start_ts >= dt(start),
        c.start_ts < dt(end),
    )
    total = int(conn.execute(select(func.count()).where(*where)).scalar_one())
    top = max(1, int(total * share)) if total else 0
    stmt = select(c.trace_id, c.duration_ms).where(*where).order_by(c.duration_ms.desc())
    return total, [(t, float(d)) for t, d in conn.execute(stmt.limit(top))]


def llm_time(conn: Connection, trace_ids: list[str]) -> float:
    """Milliseconds spent in AI steps while these requests were open (overlaps counted once;
    a judge that runs after the response does not count)."""
    if not trace_ids:
        return 0.0
    c = Span.__table__.c
    stmt = select(c.trace_id, c.kind, c.start_ts, c.duration_ms).where(
        c.trace_id.in_(trace_ids), c.kind.in_(("http_server", "llm"))
    )
    roots: dict[str, tuple[float, float]] = {}
    llm: dict[str, list[tuple[float, float]]] = {}
    for tid, kind, start, dur in conn.execute(stmt):
        a = epoch(start) * 1000
        if kind == "http_server":
            roots[tid] = (a, a + float(dur))
        else:
            llm.setdefault(tid, []).append((a, a + float(dur)))
    return sum(time_inside(*roots[t], llm.get(t, [])) for t in roots)


def error_messages(conn: Connection, app: str, env: str, since: float, recent: float):
    """[(message, first ts, last ts, count since `recent`)] of ERROR/CRITICAL logs since `since`.

    Messages are grouped as written; the rule masks numbers and ids afterwards.
    """
    c = logs.c
    recent_n = func.sum(case((c.ts >= dt(recent), 1), else_=0))
    stmt = (
        select(c.msg, func.min(c.ts), func.max(c.ts), recent_n)
        .where(
            c.service == app,
            c.env == env,
            c.level.in_(("ERROR", "CRITICAL")),
            c.ts >= dt(since),
        )
        .group_by(c.msg)
    )
    return [(m, epoch(lo), epoch(hi), int(n or 0)) for m, lo, hi, n in conn.execute(stmt)]


def latest_runs_by_version(conn: Connection, app: str, mode: str) -> list[tuple[str, str]]:
    """[(prompt_version, run_id)] newest first: the latest run of each prompt version."""
    r = EvalRun.__table__.c
    stmt = (
        select(r.prompt_version, r.run_id)
        .where(r.service == app, r.mode == mode)
        .order_by(r.started_at.desc())
    )
    seen: dict[str, str] = {}
    for version, run_id in conn.execute(stmt):
        seen.setdefault(version, run_id)
    return list(seen.items())


def run_means(conn: Connection, run_id: str) -> dict[str, tuple[float, int]]:
    """{evaluator: (mean value, cases)} for one run."""
    s = EvalScore.__table__.c
    stmt = (
        select(s.evaluator, func.avg(s.value), func.count())
        .where(s.run_id == run_id)
        .group_by(s.evaluator)
    )
    return {e: (float(m), int(n)) for e, m, n in conn.execute(stmt)}


def online_means(
    conn: Connection, app: str, start: float, end: float
) -> dict[str, tuple[float, int]]:
    """{evaluator: (mean value, samples)} of live (online) eval scores in [start, end)."""
    s, r = EvalScore.__table__.c, EvalRun.__table__.c
    stmt = (
        select(s.evaluator, func.avg(s.value), func.count())
        .join_from(EvalScore, EvalRun, s.run_id == r.run_id)
        .where(r.service == app, r.mode == "online", s.ts >= dt(start), s.ts < dt(end))
        .group_by(s.evaluator)
    )
    return {e: (float(m), int(n)) for e, m, n in conn.execute(stmt)}
