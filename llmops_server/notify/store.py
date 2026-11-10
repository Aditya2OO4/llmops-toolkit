"""Alert settings and the send log. Everything is off until the owner turns it on."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Connection, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.api_ui.queries import dt
from llmops_server.models_ui import alert_settings, notifications
from llmops_server.ui_view import epoch

S, N = alert_settings.c, notifications.c


@dataclass
class Settings:
    app: str
    env: str
    enabled: bool = False
    enabled_since: float | None = None
    scope: str = "guard"  # guard | all
    webhook_url: str = ""
    webhook_secret: str = ""
    emails: list[str] = field(default_factory=list)
    quiet_enabled: bool = False
    quiet_start: int = 22
    quiet_end: int = 7
    quiet_allow_action: bool = False
    utc_offset_min: int = 0
    digest_hour: int = 9
    updated_at: float = 0.0


def _from_row(row: Any) -> Settings:
    return Settings(
        app=row.service,
        env=row.env,
        enabled=row.enabled,
        enabled_since=epoch(row.enabled_since) if row.enabled_since is not None else None,
        scope=row.scope,
        webhook_url=row.webhook_url,
        webhook_secret=row.webhook_secret,
        emails=list(row.emails),
        quiet_enabled=row.quiet_enabled,
        quiet_start=row.quiet_start,
        quiet_end=row.quiet_end,
        quiet_allow_action=row.quiet_allow_action,
        utc_offset_min=row.utc_offset_min,
        digest_hour=row.digest_hour,
        updated_at=epoch(row.updated_at),
    )


def get(conn: Connection, app: str, env: str) -> Settings:
    row = conn.execute(select(alert_settings).where(S.service == app, S.env == env)).first()
    return _from_row(row) if row is not None else Settings(app=app, env=env)


def enabled_all(conn: Connection) -> list[Settings]:
    return [_from_row(r) for r in conn.execute(select(alert_settings).where(S.enabled.is_(True)))]


def save(conn: Connection, new: Settings, now: float) -> Settings:
    """Store settings. `enabled_since` is set when alerts go from off to on, so findings that
    already existed are never sent in a burst."""
    old = get(conn, new.app, new.env)
    if not new.enabled:
        new.enabled_since = None
    elif old.enabled and old.enabled_since is not None:
        new.enabled_since = old.enabled_since
    else:
        new.enabled_since = now
    values = {
        "enabled": new.enabled,
        "enabled_since": dt(new.enabled_since) if new.enabled_since is not None else None,
        "scope": new.scope,
        "webhook_url": new.webhook_url,
        "webhook_secret": new.webhook_secret,
        "emails": new.emails,
        "quiet_enabled": new.quiet_enabled,
        "quiet_start": new.quiet_start,
        "quiet_end": new.quiet_end,
        "quiet_allow_action": new.quiet_allow_action,
        "utc_offset_min": new.utc_offset_min,
        "digest_hour": new.digest_hour,
        "updated_at": dt(now),
    }
    insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}[conn.dialect.name]
    stmt = insert(alert_settings).values(service=new.app, env=new.env, **values)
    conn.execute(stmt.on_conflict_do_update(index_elements=["service", "env"], set_=values))
    return get(conn, new.app, new.env)


def record(
    conn: Connection,
    app: str,
    env: str,
    insight_id: str | None,
    channel: str,
    kind: str,
    error: str,
    now: float,
) -> None:
    conn.execute(
        notifications.insert().values(
            ts=dt(now),
            service=app,
            env=env,
            insight_id=insight_id,
            channel=channel,
            kind=kind,
            status="failed" if error else "sent",
            error=error[:200],
        )
    )


def settled(
    conn: Connection,
    ids: list[str],
    channel: str,
    max_attempts: int,
    now: float,
    retry_after_s: float = 300.0,
) -> set[str]:
    """Findings to leave alone on this channel: sent, failed `max_attempts` times, or failed so
    recently that the next try should wait."""
    if not ids:
        return set()
    stmt = (
        select(N.insight_id, N.status, func.count(), func.max(N.ts))
        .where(N.insight_id.in_(ids), N.channel == channel, N.kind != "test")
        .group_by(N.insight_id, N.status)
    )
    done: set[str] = set()
    for insight_id, status, n, last in conn.execute(stmt):
        if status == "sent" or n >= max_attempts or now - epoch(last) < retry_after_s:
            done.add(insight_id)
    return done


def last_digest(conn: Connection, app: str, env: str, channel: str) -> float:
    stmt = select(func.max(N.ts)).where(
        N.service == app, N.env == env, N.channel == channel, N.kind == "digest"
    )
    ts = conn.execute(stmt).scalar()
    return epoch(ts) if ts is not None else 0.0


def recent(conn: Connection, app: str, env: str, limit: int = 20) -> list[Any]:
    stmt = (
        select(notifications)
        .where(N.service == app, N.env == env)
        .order_by(N.ts.desc(), N.id.desc())
        .limit(limit)
    )
    return list(conn.execute(stmt))
