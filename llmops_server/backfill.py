"""Rebuild the UI rollups from the raw tables. Idempotent: running it twice gives the same totals.

The server runs it at startup when the rollups are empty and raw data exists (everything is
rebuilt then). One-off:
    python -m llmops_server.backfill        (or `llmops backfill` for the Docker stack)
The one-off run rebuilds only the time range every raw table still covers (the shortest raw
retention, 7 days by default) and leaves older rollup buckets alone: they are kept 90 days, raw
rows are not, so recomputing them would erase history (review-1 F-012).
On PostgreSQL the rollup tables are locked for the rebuild, so a concurrent ingest batch waits and
is then counted exactly once.
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, delete, exists, select, text

from llmops_server.appmap import rebuild as appmap_rebuild
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task
from llmops_server.models_map import MAP_TABLES
from llmops_server.models_ui import ROLLUPS, logs
from llmops_server.rollups import Rollups, RouteCap

log = logging.getLogger("llmops_server")
CHUNK = 20_000


def covered_since(
    spans_days: float, days: float, logs_days: float, now: datetime | None = None
) -> datetime:
    """First whole minute that every raw table still holds in full (its shortest retention)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=min(spans_days, days, logs_days))
    return since.replace(second=0, microsecond=0) + timedelta(minutes=1)


def _sources(since: datetime | None = None) -> list[tuple[str, object]]:
    s, c, t = Span.__table__, LlmCall.__table__, Task.__table__
    scores, runs = EvalScore.__table__, EvalRun.__table__

    def only(stmt, col):  # restrict a source to the rebuilt range
        return stmt if since is None else stmt.where(col >= since)

    return [
        (
            "spans",
            only(
                select(s.c.service, s.c.env, s.c.kind, s.c.start_ts, s.c.duration_ms, s.c.attrs),
                s.c.start_ts,
            ).order_by(s.c.start_ts),
        ),
        ("llm_calls", only(select(c), c.c.ts).order_by(c.c.ts)),
        ("tasks", only(select(t.c.service, t.c.env, t.c.state, t.c.ts), t.c.ts)),
        (
            "eval_scores",
            only(
                select(runs.c.service, runs.c.env, scores.c.ts).join(
                    runs, runs.c.run_id == scores.c.run_id
                ),
                scores.c.ts,
            ),
        ),
        ("logs", only(select(logs.c.service, logs.c.env, logs.c.ts), logs.c.ts)),
    ]


def _rows(conn, stmt) -> Iterator[dict]:
    # Stream on the statement only: Connection.execution_options() changes the connection itself,
    # which would turn the rollup INSERTs into server-side cursors too (fails on PostgreSQL).
    for row in conn.execute(stmt.execution_options(yield_per=CHUNK)).mappings():
        yield dict(row)


def has_rollups(engine: Engine) -> bool:
    table = ROLLUPS["minute_rollups"][0]
    with engine.connect() as conn:
        return conn.execute(select(exists().select_from(table))).scalar_one()


def has_raw(engine: Engine) -> bool:
    with engine.connect() as conn:
        for model in (Span, LlmCall, Task, EvalScore):
            if conn.execute(select(exists().select_from(model.__table__))).scalar_one():
                return True
    return False


def backfill(engine: Engine, since: datetime | None = None) -> dict[str, int]:
    """Delete and recompute rollups in one transaction; returns raw rows read per table.

    With `since` (a whole minute, UTC) only buckets from that minute on are rebuilt."""
    counts: dict[str, int] = {}
    cap = RouteCap()  # oldest routes win, as they did at ingest
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            names = ", ".join([*ROLLUPS, *MAP_TABLES, "steps"])
            conn.execute(text(f"LOCK TABLE {names} IN EXCLUSIVE MODE"))
        for table, _ in ROLLUPS.values():
            conn.execute(
                delete(table) if since is None else delete(table).where(table.c.bucket_ts >= since)
            )
        for name, stmt in _sources(since):
            acc, n = Rollups(cap), 0
            for row in _rows(conn, stmt):
                acc.add(name, row)
                n += 1
                if n % CHUNK == 0:
                    acc.upsert(conn)
                    acc = Rollups(cap)
            if not acc.empty():
                acc.upsert(conn)
            counts[name] = n
        counts |= {f"map_{k}": v for k, v in appmap_rebuild.rebuild(conn, since).items()}
    return counts


def backfill_if_empty(engine: Engine) -> dict[str, int] | None:
    if has_rollups(engine) or not has_raw(engine):
        return None
    started = time.monotonic()
    counts = backfill(engine)
    log.info("backfill: rollups rebuilt from %s in %.1fs", counts, time.monotonic() - started)
    return counts


def main(argv: list[str] | None = None) -> None:
    from llmops_server.config import ServerSettings
    from llmops_server.db import make_engine, migrate

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    cfg = ServerSettings()
    migrate(cfg.db_url)
    since = covered_since(cfg.retention_spans_days, cfg.retention_days, cfg.retention_logs_days)
    started = time.monotonic()
    counts = backfill(make_engine(cfg.db_url), since)
    print(
        f"backfill: rebuilt rollups from {since:%Y-%m-%d %H:%M} UTC on, from {counts} "
        f"in {time.monotonic() - started:.1f}s; older buckets were left as they are"
    )


if __name__ == "__main__":
    main()
