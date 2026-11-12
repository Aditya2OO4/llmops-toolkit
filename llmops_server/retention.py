"""Retention: delete old rows so Postgres does not grow forever.

spans older than LLMOPS_RETENTION_SPANS_DAYS (default 7); llm_calls, tasks, eval_scores older
than LLMOPS_RETENTION_DAYS (default 90), then eval_runs that have no scores left.
Product UI tables: logs older than LLMOPS_RETENTION_LOGS_DAYS (default 7), rollups older than
LLMOPS_RETENTION_ROLLUPS_DAYS (default 90), resolved insights after the same time.
The server runs it every LLMOPS_RETENTION_INTERVAL_S (default daily; 0 = off). One-off / cron:
    python -m llmops_server.retention --once
"""

from __future__ import annotations

import argparse
import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, delete, exists, select

from llmops_server import locks
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task
from llmops_server.models_ui import ROLLUPS, insights, interactions, logs

log = logging.getLogger("llmops_server")


def purge(
    engine: Engine, spans_days: float, days: float, now: datetime | None = None
) -> dict[str, int]:
    """Delete expired rows; returns {table: rows deleted}."""
    now = now or datetime.now(timezone.utc)
    span_cut, cut = now - timedelta(days=spans_days), now - timedelta(days=days)
    counts: dict[str, int] = {}
    with engine.begin() as conn:
        counts["spans"] = conn.execute(delete(Span).where(Span.start_ts < span_cut)).rowcount
        for model in (LlmCall, Task, EvalScore):
            stmt = delete(model).where(model.ts < cut)
            counts[model.__tablename__] = conn.execute(stmt).rowcount
        has_scores = exists(select(EvalScore.id).where(EvalScore.run_id == EvalRun.run_id))
        stmt = delete(EvalRun).where(EvalRun.started_at < cut, ~has_scores)
        counts["eval_runs"] = conn.execute(stmt).rowcount
    return counts


def purge_ui(
    engine: Engine,
    logs_days: float,
    rollups_days: float,
    now: datetime | None = None,
    guard_days: float = 8.0,
) -> dict[str, int]:
    """Delete expired product-UI rows (logs copy, rollups); returns {table: rows deleted}."""
    now = now or datetime.now(timezone.utc)
    counts: dict[str, int] = {}
    with engine.begin() as conn:
        cut = now - timedelta(days=logs_days)
        counts["logs"] = conn.execute(delete(logs).where(logs.c.ts < cut)).rowcount
        cut = now - timedelta(days=rollups_days)
        for name, (table, _) in ROLLUPS.items():
            when = now - timedelta(days=guard_days) if name == "client_rollups" else cut
            counts[name] = conn.execute(delete(table).where(table.c.bucket_ts < when)).rowcount
        guard_cut = now - timedelta(days=guard_days)
        stmt = delete(interactions).where(interactions.c.ts < guard_cut)
        counts["interactions"] = conn.execute(stmt).rowcount
        stmt = delete(insights).where(insights.c.status == "resolved", insights.c.resolved_at < cut)
        counts["insights"] = conn.execute(stmt).rowcount
    return counts


class RetentionJob:
    """Background thread: purge now, then every `interval_s` seconds. stop() ends it."""

    def __init__(
        self,
        engine: Engine,
        spans_days: float,
        days: float,
        interval_s: float,
        logs_days: float = 7,
        rollups_days: float = 90,
        guard_days: float = 8.0,
    ) -> None:
        self.logs_days, self.rollups_days, self.guard_days = logs_days, rollups_days, guard_days
        self.engine, self.spans_days, self.days, self.interval_s = (
            engine,
            spans_days,
            days,
            interval_s,
        )
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="llmops-retention", daemon=True)

    def start(self) -> None:
        if self.interval_s > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                with locks.advisory_lock(self.engine, locks.RETENTION) as got:
                    if got:  # another server process is already purging this round
                        counts = purge(self.engine, self.spans_days, self.days)
                        counts |= purge_ui(
                            self.engine,
                            self.logs_days,
                            self.rollups_days,
                            guard_days=self.guard_days,
                        )
                        if any(counts.values()):
                            log.info("retention: deleted %s", counts)
            except Exception as exc:  # noqa: BLE001 - try again next interval
                log.warning("retention failed: %s", exc)
            self._stop.wait(self.interval_s)


def main(argv: list[str] | None = None) -> None:
    from llmops_server.config import ServerSettings
    from llmops_server.db import make_engine

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="purge once and exit")
    parser.parse_args(argv)
    s = ServerSettings()
    engine = make_engine(s.db_url)
    counts = purge(engine, s.retention_spans_days, s.retention_days)
    counts |= purge_ui(
        engine, s.retention_logs_days, s.retention_rollups_days, guard_days=s.guard_retention_days
    )
    print(
        f"retention: spans > {s.retention_spans_days:g}d, other rows > {s.retention_days:g}d; "
        f"deleted {counts}"
    )


if __name__ == "__main__":
    main()
