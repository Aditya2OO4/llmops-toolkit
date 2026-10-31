"""The ignore list (docs/GUARD.md Section 5): "Ignore this client" and "Mark as expected"."""

from __future__ import annotations

from sqlalchemy import Connection, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.api_ui.queries import dt
from llmops_server.models_ui import guard_ignores, insights
from llmops_server.ui_view import epoch

G, N = guard_ignores.c, insights.c


def _finding_clients(evidence: dict) -> set[str]:
    return {
        str(link.get("query", {}).get("client", ""))
        for link in evidence.get("links", [])
        if isinstance(link, dict)
    } - {""}


def ignore(conn: Connection, app: str, env: str, client: str, route: str, now: float) -> int:
    """Remember the choice and resolve matching open findings now. Returns findings resolved."""
    insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}[conn.dialect.name]
    stmt = insert(guard_ignores).values(
        service=app, env=env, client=client, route=route, created_at=dt(now)
    )
    conn.execute(stmt.on_conflict_do_nothing())
    open_rows = conn.execute(
        select(insights).where(
            N.service == app, N.env == env, N.status == "open", N.rule_id.like("GUARD-%")
        )
    ).all()
    resolved = 0
    for row in open_rows:
        if client not in _finding_clients(row.evidence):
            continue
        if route and row.subject != f"{client}:{route}":
            continue  # "expected on this page" only silences that page's finding
        values = {"status": "resolved", "resolved_at": dt(now)}
        conn.execute(insights.update().where(N.id == row.id).values(**values))
        resolved += 1
    return resolved


def unignore(conn: Connection, app: str, env: str, client: str, route: str) -> bool:
    stmt = delete(guard_ignores).where(
        G.service == app, G.env == env, G.client == client, G.route == route
    )
    return conn.execute(stmt).rowcount > 0


def listing(conn: Connection, app: str, env: str) -> list[tuple[str, str, float]]:
    stmt = (
        select(G.client, G.route, G.created_at)
        .where(G.service == app, G.env == env)
        .order_by(G.created_at.desc())
    )
    return [(c, r, epoch(ts)) for c, r, ts in conn.execute(stmt)]
