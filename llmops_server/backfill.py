"""Rebuild the UI rollups from the raw tables. Idempotent: running it twice gives the same totals.

The server runs it at startup when the rollups are empty and raw data exists. One-off:
    python -m llmops_server.backfill        (or `llmops backfill` for the Docker stack)
On PostgreSQL the rollup tables are locked for the rebuild, so a concurrent ingest batch waits and
is then counted exactly once.
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Iterator

from sqlalchemy import Engine, delete, exists, select, text

from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task
from llmops_server.models_ui import ROLLUPS, logs
from llmops_server.rollups import Rollups, RouteCap

log = logging.getLogger("llmops_server")
CHUNK = 20_000


def _sources() -> list[tuple[str, object]]:
    s, c, t = Span.__table__, LlmCall.__table__, Task.__table__
    scores, runs = EvalScore.__table__, EvalRun.__table__
    return [
        (
            "spans",
            select(
                s.c.service, s.c.env, s.c.kind, s.c.start_ts, s.c.duration_ms, s.c.attrs
            ).order_by(s.c.start_ts),
        ),
        ("llm_calls", select(c).order_by(c.c.ts)),
        ("tasks", select(t.c.service, t.c.env, t.c.state, t.c.ts)),
        (
            "eval_scores",
            select(runs.c.service, runs.c.env, scores.c.ts).join(
                runs, runs.c.run_id == scores.c.run_id
            ),
        ),
        ("logs", select(logs.c.service, logs.c.env, logs.c.ts)),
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


def backfill(engine: Engine) -> dict[str, int]:
    """Delete and recompute all rollups in one transaction. Returns raw rows read per table."""
    counts: dict[str, int] = {}
    cap = RouteCap()  # oldest routes win, as they did at ingest
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            names = ", ".join(ROLLUPS)
            conn.execute(text(f"LOCK TABLE {names} IN EXCLUSIVE MODE"))
        for table, _ in ROLLUPS.values():
            conn.execute(delete(table))
        for name, stmt in _sources():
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
    url = ServerSettings().db_url
    migrate(url)
    started = time.monotonic()
    counts = backfill(make_engine(url))
    print(f"backfill: rebuilt rollups from {counts} in {time.monotonic() - started:.1f}s")


if __name__ == "__main__":
    main()
