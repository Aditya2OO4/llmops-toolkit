"""Engine, migrations and the batched background Postgres writer."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.models import TABLES
from llmops_server.worker import BatchWorker

log = logging.getLogger("llmops_server")
Row = tuple[str, dict]  # (table name, column values)


def make_engine(url: str) -> Engine:
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def migrate(url: str, wait_s: float = 60.0) -> None:
    """Run `alembic upgrade head`, waiting for the database to accept connections."""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    deadline = time.monotonic() + wait_s
    while True:
        try:
            engine = make_engine(url)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            engine.dispose()
            break
        except Exception as exc:  # noqa: BLE001
            if time.monotonic() > deadline:
                raise
            log.warning("database not ready (%s); retrying", type(exc).__name__)
            time.sleep(1)
    command.upgrade(cfg, "head")


class DbWriter(BatchWorker):
    name = "db-writer"

    def __init__(self, engine: Engine, max_queue: int = 50_000) -> None:
        super().__init__(max_queue=max_queue, batch_size=500, flush_s=0.5)
        self.engine = engine
        self._insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}.get(engine.dialect.name)

    def process(self, batch: list[Row]) -> None:
        grouped: dict[str, list[dict]] = {}
        seen_runs: set[str] = set()
        for table, row in batch:
            if table == "eval_runs":  # one row per run_id per batch
                if row["run_id"] in seen_runs:
                    continue
                seen_runs.add(row["run_id"])
            grouped.setdefault(table, []).append(row)
        with self.engine.begin() as conn:
            for table in ("eval_runs", "spans", "llm_calls", "tasks", "eval_scores"):
                rows = grouped.get(table)
                if not rows:
                    continue
                model = TABLES[table].__table__
                if self._insert is None:
                    conn.execute(model.insert(), rows)
                else:  # duplicates (SDK retries) are ignored, not errors
                    conn.execute(self._insert(model).on_conflict_do_nothing(), rows)
