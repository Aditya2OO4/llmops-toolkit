"""Retention: delete old rows so Postgres does not grow forever.

spans older than LLMOPS_RETENTION_SPANS_DAYS (default 7); llm_calls, tasks, eval_scores older
than LLMOPS_RETENTION_DAYS (default 90), then eval_runs that have no scores left.
Product UI tables: logs older than LLMOPS_RETENTION_LOGS_DAYS (default 7), rollups older than
LLMOPS_RETENTION_ROLLUPS_DAYS (default 90), resolved insights after the same time.
Rows are deleted in chunks of CHUNK (one short transaction each), so a big purge does not hold long
locks or write one huge WAL burst. Rows dated more than a day in the future (a wrong client clock)
are deleted too; new events are clamped at ingest. `notifications` follow the rollups' age.
The server runs it every LLMOPS_RETENTION_INTERVAL_S (default daily; 0 = off); after a failed run it
tries again after RETRY_S (5 minutes). One-off / cron:
    python -m llmops_server.retention --once
"""

from __future__ import annotations

import argparse
import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, and_, delete, exists, or_, select, tuple_

from llmops_server import locks
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task
from llmops_server.models_map import MAP_TABLES, steps
from llmops_server.models_ui import ROLLUPS, insights, interactions, logs, notifications

log = logging.getLogger("llmops_server")
CHUNK = 10_000
RETRY_S = 300.0
FUTURE = timedelta(days=1)  # newer than this is a wrong clock, not data


def delete_chunked(engine: Engine, table, where, chunk: int = CHUNK) -> int:
    """Delete the rows `where(t)` selects, `chunk` rows per transaction. Returns rows deleted.
    `where` gets the table (or an alias of it) and returns the condition."""
    keys = list(table.primary_key.columns)
    total = 0
    while True:
        inner = table.alias()
        pick = select(*[inner.c[k.name] for k in keys]).where(where(inner)).limit(chunk)
        target = keys[0] if len(keys) == 1 else tuple_(*keys)
        with engine.begin() as conn:
            n = conn.execute(delete(table).where(target.in_(pick))).rowcount
        total += n
        if n < chunk:
            return total


def _expired(column, cut: datetime, future: datetime):
    return lambda t: or_(t.c[column] < cut, t.c[column] > future)


def purge(
    engine: Engine, spans_days: float, days: float, now: datetime | None = None
) -> dict[str, int]:
    """Delete expired rows; returns {table: rows deleted}."""
    now = now or datetime.now(timezone.utc)
    span_cut, cut, future = (
        now - timedelta(days=spans_days),
        now - timedelta(days=days),
        now + FUTURE,
    )
    counts: dict[str, int] = {}
    counts["spans"] = delete_chunked(engine, Span.__table__, _expired("start_ts", span_cut, future))
    for model in (LlmCall, Task, EvalScore):
        table = model.__table__
        counts[model.__tablename__] = delete_chunked(engine, table, _expired("ts", cut, future))
    scores = EvalScore.__table__

    def old_run_without_scores(t):
        has_scores = exists(select(scores.c.id).where(scores.c.run_id == t.c.run_id))
        return and_(or_(t.c.started_at < cut, t.c.started_at > future), ~has_scores)

    counts["eval_runs"] = delete_chunked(engine, EvalRun.__table__, old_run_without_scores)
    return counts


def purge_ui(
    engine: Engine,
    logs_days: float,
    rollups_days: float,
    now: datetime | None = None,
    guard_days: float = 8.0,
    map_days: float = 15.0,
) -> dict[str, int]:
    """Delete expired product-UI rows (logs, rollups, app map); returns {table: rows deleted}."""
    now = now or datetime.now(timezone.utc)
    future = now + FUTURE
    cut = now - timedelta(days=rollups_days)
    counts: dict[str, int] = {}
    logs_cut = now - timedelta(days=logs_days)
    counts["logs"] = delete_chunked(engine, logs, _expired("ts", logs_cut, future))
    for name, (table, _) in ROLLUPS.items():
        when = now - timedelta(days=guard_days) if name == "client_rollups" else cut
        counts[name] = delete_chunked(engine, table, _expired("bucket_ts", when, future))
    map_cut = now - timedelta(
        days=map_days
    )  # twice the longest range: the "before" period needs it
    for name, (table, _) in MAP_TABLES.items():
        counts[name] = delete_chunked(engine, table, _expired("bucket_ts", map_cut, future))
    counts["steps"] = delete_chunked(engine, steps, _expired("last_seen", map_cut, future))
    guard_cut = now - timedelta(days=guard_days)
    counts["interactions"] = delete_chunked(engine, interactions, _expired("ts", guard_cut, future))
    counts["notifications"] = delete_chunked(engine, notifications, _expired("ts", cut, future))

    def old_resolved(t):
        return and_(t.c.status == "resolved", t.c.resolved_at < cut)

    counts["insights"] = delete_chunked(engine, insights, old_resolved)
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
        map_days: float = 15.0,
    ) -> None:
        self.logs_days, self.rollups_days, self.guard_days = logs_days, rollups_days, guard_days
        self.map_days = map_days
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
            wait = self.interval_s
            try:
                with locks.advisory_lock(self.engine, locks.RETENTION) as got:
                    if got:  # another server process is already purging this round
                        counts = purge(self.engine, self.spans_days, self.days)
                        counts |= purge_ui(
                            self.engine,
                            self.logs_days,
                            self.rollups_days,
                            guard_days=self.guard_days,
                            map_days=self.map_days,
                        )
                        if any(counts.values()):
                            log.info("retention: deleted %s", counts)
            except Exception as exc:  # noqa: BLE001 - try again soon, not after a whole interval
                log.warning("retention failed: %s", exc)
                wait = min(self.interval_s, RETRY_S)
            self._stop.wait(wait)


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
        engine,
        s.retention_logs_days,
        s.retention_rollups_days,
        guard_days=s.guard_retention_days,
        map_days=s.retention_map_days,
    )
    print(
        f"retention: spans > {s.retention_spans_days:g}d, other rows > {s.retention_days:g}d; "
        f"deleted {counts}"
    )


if __name__ == "__main__":
    main()
