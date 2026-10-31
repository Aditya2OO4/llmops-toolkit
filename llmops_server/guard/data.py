"""Guard queries over client_rollups, guard_ignores and the spans of LLM calls."""

from __future__ import annotations

from sqlalchemy import Connection, func, select

from llmops_server.api_ui.queries import dt
from llmops_server.models import Span
from llmops_server.models_ui import client_rollups, guard_ignores

K, G = client_rollups.c, guard_ignores.c


def ignored(conn: Connection, app: str, env: str) -> tuple[set[str], set[tuple[str, str]]]:
    """(clients ignored entirely, (client, route) pairs marked as expected)."""
    stmt = select(G.client, G.route).where(G.service == app, G.env == env)
    whole: set[str] = set()
    pairs: set[tuple[str, str]] = set()
    for client, route in conn.execute(stmt):
        if route:
            pairs.add((client, route))
        else:
            whole.add(client)
    return whole, pairs


def per_client(
    conn: Connection, app: str, env: str, start: float, end: float
) -> dict[str, dict[str, float | str]]:
    """client -> requests, active minutes and ua_family over [start, end)."""
    stmt = (
        select(
            K.client,
            func.sum(K.requests),
            func.count(func.distinct(K.bucket_ts)),
            func.max(K.ua_family),
        )
        .where(K.service == app, K.env == env, K.bucket_ts >= dt(start), K.bucket_ts < dt(end))
        .group_by(K.client)
    )
    return {
        c: {"requests": float(n), "minutes": float(m), "ua": ua}
        for c, n, m, ua in conn.execute(stmt)
    }


def route_hits(
    conn: Connection, app: str, env: str, start: float, end: float, classes: tuple[str, ...]
) -> dict[tuple[str, str], tuple[float, str]]:
    """(client, route) -> (requests, ua_family) for the given status classes."""
    stmt = (
        select(K.client, K.route, func.sum(K.requests), func.max(K.ua_family))
        .where(
            K.service == app,
            K.env == env,
            K.bucket_ts >= dt(start),
            K.bucket_ts < dt(end),
            K.status_class.in_(classes),
        )
        .group_by(K.client, K.route)
    )
    return {(c, r): (float(n), ua) for c, r, n, ua in conn.execute(stmt)}


def ua_totals(
    conn: Connection, app: str, env: str, start: float, end: float, families: list[str]
) -> dict[str, dict[str, float]]:
    """Declared ua_family -> {client: requests} over [start, end)."""
    stmt = (
        select(K.ua_family, K.client, func.sum(K.requests))
        .where(
            K.service == app,
            K.env == env,
            K.bucket_ts >= dt(start),
            K.bucket_ts < dt(end),
            K.ua_family.in_(families),
        )
        .group_by(K.ua_family, K.client)
    )
    out: dict[str, dict[str, float]] = {}
    for fam, client, n in conn.execute(stmt):
        out.setdefault(fam, {})[client] = float(n)
    return out


def llm_spans(
    conn: Connection, app: str, env: str, start: float, end: float, limit: int
) -> list[dict]:
    """Attrs of recent LLM spans that kept their text (LLMOPS_CAPTURE_CONTENT=true)."""
    s = Span.__table__.c
    stmt = (
        select(s.trace_id, s.attrs)
        .where(
            s.service == app,
            s.env == env,
            s.kind == "llm",
            s.start_ts >= dt(start),
            s.start_ts < dt(end),
        )
        .order_by(s.start_ts.desc())
        .limit(limit)
    )
    return [
        {"trace_id": t, **a}
        for t, a in conn.execute(stmt)
        if isinstance(a, dict) and ("llm.prompt" in a or "llm.response" in a)
    ]
