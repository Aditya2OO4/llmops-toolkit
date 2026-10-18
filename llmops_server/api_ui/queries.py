"""Read-side queries over the rollup tables (PostgreSQL or SQLite). No business wording here."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Connection, and_, func, select

from llmops_server.models import EvalRun, EvalScore
from llmops_server.models_ui import (
    HTTP_BOUNDS_MS,
    HTTP_COLS,
    MINUTE_INT,
    minute_rollups,
    model_rollups,
)
from llmops_server.ui_view import epoch

RANGES = {"1h": 3600, "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400}
M = minute_rollups.c


def dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def percentile(counts: list[float], q: float, bounds: tuple[int, ...] = HTTP_BOUNDS_MS):
    """Approximate percentile in ms: linear interpolation inside the bucket (0 below the first)."""
    total = sum(counts)
    if total <= 0:
        return None
    rank, seen = q * total, 0.0
    for i, n in enumerate(counts):
        if n and seen + n >= rank:
            if i >= len(bounds):  # overflow bucket: the best we can say is "at least the top bound"
                return float(bounds[-1])
            low = 0.0 if i == 0 else float(bounds[i - 1])
            return low + (bounds[i] - low) * (rank - seen) / n
        seen += n
    return float(bounds[-1])


def apps(conn: Connection) -> list[tuple[str, str, float]]:
    """(service, env, last minute with events) for every app/env, newest first."""
    stmt = select(M.service, M.env, func.max(M.bucket_ts)).group_by(M.service, M.env)
    rows = [(s, e, epoch(ts)) for s, e, ts in conn.execute(stmt)]
    return sorted(rows, key=lambda r: r[2], reverse=True)


def setup_totals(conn: Connection) -> tuple[int, float | None]:
    events, first = conn.execute(select(func.sum(M.events), func.min(M.bucket_ts))).one()
    return int(events or 0), (epoch(first) if first is not None else None)


def totals(conn: Connection, service: str, env: str, start: float, end: float) -> dict[str, float]:
    cols = [*MINUTE_INT, "cost_usd"]
    stmt = select(*(func.coalesce(func.sum(M[c]), 0) for c in cols)).where(
        M.service == service, M.env == env, M.bucket_ts >= dt(start), M.bucket_ts < dt(end)
    )
    return dict(zip(cols, conn.execute(stmt).one(), strict=True))


def minutes(conn: Connection, service: str, env: str, start: float, end: float) -> dict[int, dict]:
    """Per-minute rows keyed by epoch minute."""
    cols = ["requests", "failed_5xx", *HTTP_COLS]
    stmt = select(M.bucket_ts, *(M[c] for c in cols)).where(
        M.service == service, M.env == env, M.bucket_ts >= dt(start), M.bucket_ts < dt(end)
    )
    return {int(epoch(r[0])): dict(zip(cols, r[1:], strict=True)) for r in conn.execute(stmt)}


def first_seen(conn: Connection, service: str, env: str) -> float | None:
    stmt = select(func.min(M.bucket_ts)).where(M.service == service, M.env == env)
    value = conn.execute(stmt).scalar_one()
    return epoch(value) if value is not None else None


def last_seen(conn: Connection, service: str, env: str) -> float:
    """Start of the newest minute with events (0 when there is none)."""
    stmt = select(func.max(M.bucket_ts)).where(M.service == service, M.env == env)
    value = conn.execute(stmt).scalar_one()
    return epoch(value) if value is not None else 0.0


def prompt_versions_first_seen(conn: Connection, service: str, env: str) -> list[tuple[str, float]]:
    c = model_rollups.c
    stmt = (
        select(c.prompt_version, func.min(c.bucket_ts))
        .where(c.service == service, c.env == env, c.prompt_version != "")
        .group_by(c.prompt_version)
    )
    return sorted(((v, epoch(ts)) for v, ts in conn.execute(stmt)), key=lambda r: r[1])


def _run_score(conn: Connection, run_id: str) -> float | None:
    s = EvalScore.__table__.c
    mean = conn.execute(select(func.avg(s.value)).where(s.run_id == run_id)).scalar_one()
    return None if mean is None else round(float(mean) * 100, 1)


def quality(conn: Connection, service: str) -> dict | None:
    """Latest eval run of the app and the latest run of a different prompt version before it."""
    r = EvalRun.__table__.c
    latest = conn.execute(
        select(r.run_id, r.prompt_version, r.mode, r.started_at)
        .where(r.service == service)
        .order_by(r.started_at.desc())
        .limit(1)
    ).first()
    if latest is None:
        return None
    score = _run_score(conn, latest.run_id)
    if score is None:
        return None
    previous = conn.execute(
        select(r.run_id, r.prompt_version)
        .where(
            and_(
                r.service == service,
                r.prompt_version != latest.prompt_version,
                r.started_at < latest.started_at,
            )
        )
        .order_by(r.started_at.desc())
        .limit(1)
    ).first()
    return {
        "score": score,
        "previous_score": _run_score(conn, previous.run_id) if previous else None,
        "version": latest.prompt_version,
        "previous_version": previous.prompt_version if previous else None,
        "kind": "live_sample" if latest.mode == "online" else "test_run",
    }
