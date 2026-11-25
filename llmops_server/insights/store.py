"""The insights table: upsert findings by fingerprint, resolve, snooze, and read for the API.

- One open row per fingerprint (rule + app + env + subject): the same problem updates in place.
- An open row whose rule stopped matching for `resolve_after_s` becomes resolved; if it comes
  back later it is a new row, so the Resolved tab keeps its history.
- Snooze hides a row until `snoozed_until`; it is still evaluated, and re-appears at once when
  its severity rises above the one it had when snoozed.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Connection, select

from llmops_server.api_ui.models import Insight
from llmops_server.api_ui.queries import dt
from llmops_server.insights.config import InsightsConfig
from llmops_server.insights.model import Finding, rank
from llmops_server.models_ui import insights
from llmops_server.ui_view import epoch

C = insights.c


def fingerprint(rule_id: str, app: str, env: str, subject: str) -> str:
    key = f"{rule_id}\x1f{app}\x1f{env}\x1f{subject}".encode()
    return hashlib.sha1(key, usedforsecurity=False).hexdigest()  # an id, not a secret


def _content(f: Finding) -> dict[str, Any]:
    return {
        "severity": f.severity,
        "critical": f.critical,
        "title": f.title[:500],
        "why_it_matters": f.why_it_matters[:500],
        "what_to_check": f.what_to_check,
        "evidence": {"numbers": f.numbers, "links": f.links},
        "how_decided": f.how_decided[:1000],
    }


def apply(
    conn: Connection,
    app: str,
    env: str,
    findings: Iterable[Finding],
    now: float,
    cfg: InsightsConfig,
    skip_rules: set[str] = frozenset(),  # rules that failed this round: leave their rows alone
) -> None:
    where = (C.service == app, C.env == env, C.status == "open")
    open_rows = {r.fingerprint: r for r in conn.execute(select(insights).where(*where))}
    matched: set[str] = set()
    for f in findings:
        fp = fingerprint(f.rule_id, app, env, f.subject)
        if fp in matched:
            continue
        matched.add(fp)
        values = _content(f) | {"last_seen": dt(now)}
        row = open_rows.get(fp)
        if row is None:
            rid = "ins_" + uuid.uuid4().hex[:20]  # a recurrence is a new item
            values |= {
                "id": rid,
                "fingerprint": fp,
                "rule_id": f.rule_id,
                "service": app,
                "env": env,
                "subject": f.subject[:300],
                "status": "open",
                "first_seen": dt(now),
            }
            conn.execute(insights.insert().values(**values))
            continue
        if row.snoozed_rank is not None and rank(f.severity, f.critical) > row.snoozed_rank:
            values |= {"snoozed_until": None, "snoozed_rank": None}  # it got worse: show it
        conn.execute(insights.update().where(C.id == row.id).values(**values))
    for fp, row in open_rows.items():
        if fp in matched or row.rule_id in skip_rules:
            continue
        stale = not cfg.enabled(row.rule_id) or now - epoch(row.last_seen) >= cfg.resolve_after_s
        if stale:
            values = {"status": "resolved", "resolved_at": dt(now)}
            conn.execute(insights.update().where(C.id == row.id).values(**values))


def to_api(row: Any) -> Insight:
    return Insight(
        id=row.id,
        rule_id=row.rule_id,
        app=row.service,
        env=row.env,
        severity=row.severity,
        status=row.status,
        first_seen=epoch(row.first_seen),
        last_seen=epoch(row.resolved_at if row.status == "resolved" else row.last_seen),
        snoozed_until=epoch(row.snoozed_until) if row.snoozed_until is not None else None,
        title=row.title,
        why_it_matters=row.why_it_matters,
        what_to_check=list(row.what_to_check),
        evidence=row.evidence,
        how_decided=row.how_decided,
    )


def _snoozed(row: Any, now: float) -> bool:
    return row.snoozed_until is not None and epoch(row.snoozed_until) > now


def _order(rows: list[Any]) -> list[Any]:
    """Most severe first, then the newest problem first."""
    return sorted(
        rows, key=lambda r: (rank(r.severity, r.critical), epoch(r.first_seen)), reverse=True
    )


def open_rows(conn: Connection, app: str, env: str) -> list[Any]:
    where = (C.service == app, C.env == env, C.status == "open")
    return _order(list(conn.execute(select(insights).where(*where))))


def visible(conn: Connection, app: str, env: str, now: float) -> list[Any]:
    """Open and not snoozed, most severe first (Overview top 3, verdict, nav badge)."""
    return [r for r in open_rows(conn, app, env) if not _snoozed(r, now)]


def listing(
    conn: Connection, app: str, env: str, status: str, now: float, limit: int, offset: int
) -> tuple[list[Insight], str | None]:
    if status == "open":  # snoozed rows last, so the list reads "what to fix first"
        rows = sorted(open_rows(conn, app, env), key=lambda r: _snoozed(r, now))
        page = rows[offset : offset + limit + 1]
    else:
        stmt = (
            select(insights)
            .where(C.service == app, C.env == env, C.status == "resolved")
            .order_by(C.resolved_at.desc(), C.id)
            .offset(offset)
            .limit(limit + 1)
        )
        page = list(conn.execute(stmt))
    more = len(page) > limit
    return [to_api(r) for r in page[:limit]], (str(offset + limit) if more else None)


def snooze(conn: Connection, app: str, insight_id: str, now: float, cfg: InsightsConfig):
    """Snooze an open finding; returns the updated Insight, or None if there is no such one."""
    row = conn.execute(
        select(insights).where(C.id == insight_id, C.service == app, C.status == "open")
    ).first()
    if row is None:
        return None
    values = {
        "snoozed_until": dt(now + cfg.snooze_s),
        "snoozed_rank": rank(row.severity, row.critical),
    }
    conn.execute(insights.update().where(C.id == row.id).values(**values))
    return to_api(conn.execute(select(insights).where(C.id == row.id)).one())
