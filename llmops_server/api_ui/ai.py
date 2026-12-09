"""AI usage (docs/PRODUCT_UX.md 5.5) and time series for charts (docs/UI_API.md `series`).

Everything is read from the rollup tables except "most expensive requests" (llm_calls grouped
by trace) and the quality series (eval runs). Speeds come from latency buckets, so they are
approximate.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from sqlalchemy import Connection, func, select

from llmops_server.api_ui import queries as q
from llmops_server.api_ui import summary as summary_mod
from llmops_server.api_ui.models_ai import (
    AiGroup,
    AiUsage,
    ExpensiveRequest,
    Marker,
    Series,
)
from llmops_server.api_ui.queries import dt, percentile
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span
from llmops_server.models_ui import (
    HTTP_COLS,
    LLM_BOUNDS_MS,
    LLM_COLS,
    minute_rollups,
    model_rollups,
)
from llmops_server.ui_view import epoch

DAY = 86_400
STEP = {"1h": 60, "6h": 600, "24h": 1800, "7d": 21_600}
MR = model_rollups.c


def _groups(
    conn: Connection, app: str, env: str, start: float, end: float, by: str
) -> list[AiGroup]:
    key = [MR.provider, MR.model] if by == "model" else [MR.prompt_version]
    cols = ["calls", "errors", "cost_usd", *LLM_COLS]
    stmt = (
        select(*key, *(func.sum(MR[c]) for c in cols))
        .where(MR.service == app, MR.env == env, MR.bucket_ts >= dt(start), MR.bucket_ts < dt(end))
        .group_by(*key)
    )
    out = []
    for row in conn.execute(stmt):
        names, values = row[: len(key)], dict(zip(cols, row[len(key) :], strict=True))
        out.append(
            AiGroup(
                name=names[-1],
                provider=names[0] if by == "model" else None,
                calls=int(values["calls"] or 0),
                cost_usd=round(float(values["cost_usd"] or 0), 6),
                typical_ms=percentile(
                    [float(values[c] or 0) for c in LLM_COLS], 0.5, LLM_BOUNDS_MS
                ),
                failed=int(values["errors"] or 0),
            )
        )
    return sorted(out, key=lambda g: (-g.cost_usd, -g.calls, g.name))


def _expensive(
    conn: Connection, app: str, env: str, start: float, end: float
) -> list[ExpensiveRequest]:
    c = LlmCall.__table__.c
    cost = func.sum(c.cost_usd)
    stmt = (
        select(c.trace_id, func.min(c.ts), func.count(), cost)
        .where(c.service == app, c.env == env, c.ts >= dt(start), c.ts < dt(end), c.cost_usd > 0)
        .group_by(c.trace_id)
        .order_by(cost.desc(), c.trace_id)
        .limit(5)
    )
    rows = list(conn.execute(stmt))
    traces = [r[0] for r in rows]
    # The model that cost the most in each request (not max(model): that is alphabetical).
    by_model = conn.execute(
        select(c.trace_id, c.model, func.sum(c.cost_usd))
        .where(c.trace_id.in_(traces), c.service == app, c.env == env, c.cost_usd > 0)
        .group_by(c.trace_id, c.model)
    ).all()
    top: dict[str, tuple[float, str]] = {}
    for t, m, usd in by_model:
        if t not in top or (float(usd or 0), m) > top[t]:
            top[t] = (float(usd or 0), m)
    s = Span.__table__.c
    names = dict(
        conn.execute(
            select(s.trace_id, s.name).where(s.trace_id.in_(traces), s.kind == "http_server")
        ).all()
    )
    return [
        ExpensiveRequest(
            trace_id=t,
            ts=epoch(ts),
            what=names.get(t),
            calls=int(n),
            cost_usd=round(float(usd), 6),
            model=top[t][1],
        )
        for t, ts, n, usd in rows
    ]


def ai_usage(conn: Connection, app: str, env: str, rng: str, now: float) -> AiUsage:
    cur, usual, window, length = summary_mod.range_totals(conn, app, env, rng, now)
    start, end = now - length, now + 60
    return AiUsage(
        app=app,
        env=env,
        range=rng,
        generated_at=now,
        spend=summary_mod.spend(cur, usual, window, length),
        by_model=_groups(conn, app, env, start, end, "model"),
        by_prompt_version=_groups(conn, app, env, start, end, "prompt_version"),
        expensive=_expensive(conn, app, env, start, end),
    )


# metric -> (unit, minute columns it needs, value of one bucket from summed columns)
Value = Callable[[dict[str, float]], float | None]
METRICS: dict[str, tuple[str, list[str], Value]] = {
    "requests": ("requests", ["requests"], lambda r: r["requests"]),
    "failed_requests": ("requests", ["failed_5xx"], lambda r: r["failed_5xx"]),
    "typical_ms": ("ms", list(HTTP_COLS), lambda r: percentile([r[c] for c in HTTP_COLS], 0.5)),
    "slow_ms": ("ms", list(HTTP_COLS), lambda r: percentile([r[c] for c in HTTP_COLS], 0.95)),
    "ai_cost_usd": ("usd", ["cost_usd"], lambda r: round(r["cost_usd"], 6)),
    "ai_tokens": (
        "tokens",
        ["input_tokens", "output_tokens"],
        lambda r: r["input_tokens"] + r["output_tokens"],
    ),
}


def _buckets(conn, app, env, start: float, n: int, step: int, cols: list[str]):
    """Summed columns per bucket, and whether the period had any events at all."""
    m = minute_rollups.c
    stmt = select(m.bucket_ts, m.events, *(m[c] for c in cols)).where(
        m.service == app, m.env == env, m.bucket_ts >= dt(start), m.bucket_ts < dt(start + n * step)
    )
    sums: list[dict[str, float]] = [defaultdict(float) for _ in range(n)]
    seen = False
    for ts, events, *values in conn.execute(stmt):
        i = int((epoch(ts) - start) // step)
        seen = seen or bool(events)
        for c, v in zip(cols, values, strict=True):
            sums[i][c] += float(v or 0)
    return sums, seen


def _quality(
    conn: Connection, app: str, start: float, end: float
) -> list[tuple[float, float | None]]:
    r, s = EvalRun.__table__.c, EvalScore.__table__.c
    stmt = (
        select(r.started_at, func.avg(s.value))
        .join_from(EvalRun, EvalScore, r.run_id == s.run_id)
        .where(r.service == app, r.started_at >= dt(start), r.started_at < dt(end))
        .group_by(r.run_id, r.started_at)
        .order_by(r.started_at)
    )
    return [(epoch(ts), round(float(v) * 100, 1)) for ts, v in conn.execute(stmt)]


def series(conn: Connection, app: str, env: str, metric: str, rng: str, now: float) -> Series:
    step = STEP[rng]
    n = q.RANGES[rng] // step
    end = (now // step + 1) * step
    start = end - n * step
    markers = [
        Marker(ts=ts, label=f"Prompt version {v} started being used")
        for v, ts in q.prompt_versions_first_seen(conn, app, env)
        if start <= ts < end
    ]
    if metric == "quality":
        points = _quality(conn, app, start, end)
        return Series(
            metric=metric, unit="score", step_s=step, points=points, usual=None, markers=markers
        )
    unit, cols, value = METRICS[metric]
    sums, _ = _buckets(conn, app, env, start, n, step, cols)
    points = [(start + i * step, value(b)) for i, b in enumerate(sums)]
    usual = None
    if rng != "7d":  # usual band: the same time on earlier days, when at least 2 of 7 had data
        days = []
        for k in range(1, 8):
            past, seen = _buckets(conn, app, env, start - k * DAY, n, step, cols)
            if seen:
                days.append([value(b) for b in past])
        if len(days) >= 2:
            usual = []
            for i in range(n):
                vals = [d[i] for d in days if d[i] is not None]
                if vals:
                    usual.append((start + i * step, min(vals), max(vals)))
    return Series(
        metric=metric, unit=unit, step_s=step, points=points, usual=usual, markers=markers
    )
