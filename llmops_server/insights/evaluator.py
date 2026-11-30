"""Runs every enabled rule for each (app, environment) and stores the findings (docs/INSIGHTS.md 1).

Evaluated: every app/env with data in the last 25 hours (SILENT-001 looks back 24 h), plus every
app/env that still has open findings, so they can resolve. `InsightsJob` repeats this every
LLMOPS_INSIGHTS_INTERVAL_S seconds (default 60) in a background thread.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from sqlalchemy import Connection, Engine, select

from llmops_server import locks
from llmops_server.api_ui import queries as q
from llmops_server.api_ui.queries import dt
from llmops_server.insights import store
from llmops_server.insights.config import InsightsConfig
from llmops_server.insights.model import HOUR, Ctx, Finding
from llmops_server.insights.rules import RULES
from llmops_server.jobs import PeriodicJob
from llmops_server.models_ui import insights, minute_rollups

log = logging.getLogger("llmops_server")


def pairs(conn: Connection, now: float) -> list[tuple[str, str]]:
    m = minute_rollups.c
    recent = select(m.service, m.env).where(m.bucket_ts >= dt(now - 25 * HOUR)).distinct()
    found = {(s, e) for s, e in conn.execute(recent)}
    i = insights.c
    with_open = select(i.service, i.env).where(i.status == "open").distinct()
    found |= {(s, e) for s, e in conn.execute(with_open)}
    return sorted(found)


def evaluate_pair(
    conn: Connection, app: str, env: str, now: float, cfg: InsightsConfig
) -> tuple[list[Finding], set[str]]:
    """(findings, ids of rules that raised). One broken rule never stops the others."""
    first = q.first_seen(conn, app, env)
    last = q.last_seen(conn, app, env) if first is not None else None
    ctx = Ctx(conn=conn, app=app, env=env, now=now, first_seen=first, last_seen=last, cfg=cfg)
    findings: list[Finding] = []
    failed: set[str] = set()
    for rule in RULES.values():
        if not cfg.enabled(rule.id):
            continue
        try:
            findings.extend(rule.fn(ctx))
        except Exception:  # noqa: BLE001 - log it, keep the other rules running
            log.exception("insight rule %s failed for %s/%s", rule.id, app, env)
            failed.add(rule.id)
            conn.rollback()  # PostgreSQL refuses further queries in a failed transaction
    return findings, failed


def evaluate(engine: Engine, cfg: InsightsConfig, now: float) -> int:
    """One full round; returns the number of findings that matched."""
    with engine.connect() as conn:
        todo = pairs(conn, now)
    matched = 0
    for app, env in todo:
        with engine.connect() as conn:  # rules only read
            findings, failed = evaluate_pair(conn, app, env, now, cfg)
        with engine.begin() as conn:
            store.apply(conn, app, env, findings, now, cfg, skip_rules=failed)
        matched += len(findings)
    return matched


class InsightsJob(PeriodicJob):
    """Background thread: evaluate now, then every `interval_s` seconds. stop() ends it."""

    name = "llmops-insights"
    lock_key = locks.INSIGHTS
    failure = "insights evaluation failed: %s"

    def __init__(
        self,
        engine: Engine,
        cfg: InsightsConfig,
        interval_s: float,
        clock: Callable[[], float] = time.time,
    ) -> None:
        super().__init__(engine, interval_s)
        self.cfg, self.clock = cfg, clock

    def run_round(self) -> None:
        evaluate(self.engine, self.cfg, self.clock())
