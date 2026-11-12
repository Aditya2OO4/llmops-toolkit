"""PostgreSQL advisory locks, so two server processes do not both migrate or run the same job.

The server is built for ONE process per database (one /metrics, one set of beacon limits, one
writer queue). If a second process is started anyway (`--workers 4`, two replicas) these locks keep
the damage small: migrations run one at a time, and each background job (retention, insights,
alerts) runs in one process per round, so an alert is not sent four times (review-1 F-017).
SQLite (development) has no second process to guard against: the lock is always granted.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, text

log = logging.getLogger("llmops_server")

MIGRATE = 7_450_001
RETENTION = 7_450_002
INSIGHTS = 7_450_003
NOTIFY = 7_450_004


@contextmanager
def advisory_lock(engine: Engine, key: int, wait: bool = False) -> Iterator[bool]:
    """Hold the lock `key` for the block. With `wait=False` yields False at once when another
    process holds it (the caller skips its round); with `wait=True` blocks until it is free."""
    if engine.dialect.name != "postgresql":
        yield True
        return
    conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    got = False
    try:
        if wait:
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": key})
            got = True
        else:
            got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar())
        yield got
    finally:
        try:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
        except Exception as exc:  # noqa: BLE001 - a dead connection drops its locks anyway
            log.warning("could not release advisory lock %s (%s)", key, type(exc).__name__)
        conn.close()
