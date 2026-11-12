"""Engine, migrations and the batched background Postgres writer."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy import exc as sa_exc
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.models import TABLES
from llmops_server.models_ui import interactions, logs, route_rollups
from llmops_server.rollups import Rollups, RouteCap
from llmops_server.worker import BatchWorker

log = logging.getLogger("llmops_server")
Row = tuple[str, dict]  # (table name, column values)
WRITE_TABLES = {name: model.__table__ for name, model in TABLES.items()} | {
    "logs": logs,
    "interactions": interactions,
}
# Tables with a natural unique key: a retried event is not inserted twice, so not counted twice.
# (tasks, logs, interactions have none: a retried batch is dropped by its X-LLMOps-Batch id.)
DEDUPE_KEYS = {
    "spans": ("trace_id", "span_id"),
    "llm_calls": ("trace_id", "span_id"),
    "eval_scores": ("run_id", "case_id", "evaluator"),
}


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


def is_outage(exc: BaseException) -> bool:
    """The database could not be reached (down, restarting, pool exhausted), as opposed to
    refusing the data. An outage keeps the batch and retries; a refusal goes row by row."""
    if isinstance(exc, (sa_exc.OperationalError, sa_exc.InterfaceError, sa_exc.TimeoutError)):
        return True
    return bool(getattr(exc, "connection_invalidated", False))


class DbWriter(BatchWorker):
    name = "db-writer"
    attempts = 1  # a refused batch is not retried as a whole: it is split into single rows

    def __init__(self, engine: Engine, max_queue: int = 50_000) -> None:
        super().__init__(max_queue=max_queue, batch_size=500, flush_s=0.5)
        self.engine = engine
        self._insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}.get(engine.dialect.name)
        self._route_cap = RouteCap(self._stored_routes)

    def is_transient(self, exc: Exception) -> bool:
        return is_outage(exc)

    def give_up(self, batch: list[Row], exc: Exception) -> None:
        """The database refused something in this batch (F-002): store the rows one at a time so
        only the bad row is lost. Rows are still retried through an outage."""
        if len(batch) == 1:
            return self.discard(batch, exc)
        log.warning("db-writer: batch of %d refused (%s); storing row by row", len(batch), exc)
        runs = {row["run_id"]: (t, row) for t, row in batch if t == "eval_runs"}
        for item in batch:
            table, row = item
            # an eval score needs its run row (service/env for the rollup) in the same call
            one = (
                [runs[row["run_id"]], item]
                if table == "eval_scores" and row["run_id"] in runs
                else [item]
            )
            self._process_with_retry(one, may_split=False)

    def discard(self, batch: list[Row], exc: Exception) -> None:
        self.dropped(len(batch), "data_error")
        tables = sorted({t for t, _ in batch})
        log.error(
            "db-writer: dropped %d row(s) of %s the database refused: %s", len(batch), tables, exc
        )

    def _stored_routes(self, service: str) -> list[str]:
        stmt = select(route_rollups.c.route).where(route_rollups.c.service == service).distinct()
        with self.engine.connect() as conn:
            return list(conn.execute(stmt).scalars())

    def process(self, batch: list[Row]) -> None:
        grouped: dict[str, list[dict]] = {}
        seen_runs: set[str] = set()
        runs: dict[str, dict] = {}
        for table, row in batch:
            if table == "eval_runs":  # one row per run_id per batch
                runs[row["run_id"]] = row
                if row["run_id"] in seen_runs:
                    continue
                seen_runs.add(row["run_id"])
            grouped.setdefault(table, []).append(row)
        rollups = Rollups(self._route_cap) if self._insert else None
        with self.engine.begin() as conn:
            for table in (
                "eval_runs",
                "spans",
                "llm_calls",
                "tasks",
                "eval_scores",
                "logs",
                "interactions",
            ):
                rows = grouped.get(table)
                if not rows:
                    continue
                model = WRITE_TABLES[table]
                if self._insert is None:
                    conn.execute(model.insert(), rows)
                    continue
                stmt = self._insert(model).on_conflict_do_nothing()  # SDK retries are ignored
                dedupe = DEDUPE_KEYS.get(table)
                if dedupe:  # count only rows actually inserted, so rollups equal raw totals
                    stmt = stmt.returning(*(model.c[k] for k in dedupe))
                    inserted = {tuple(r) for r in conn.execute(stmt, rows)}
                    # A retry can land in the same batch as the original: count each key once.
                    first: dict[tuple, dict] = {}
                    for r in rows:
                        first.setdefault(tuple(r[k] for k in dedupe), r)
                    rows = [r for key, r in first.items() if key in inserted]
                else:
                    conn.execute(stmt, rows)
                for row in rows:
                    if table == "eval_scores" and row["run_id"] in runs:
                        run = runs[row["run_id"]]
                        row = {**row, "service": run["service"], "env": run["env"]}
                    rollups.add(table, row)
            if rollups is not None and not rollups.empty():
                rollups.upsert(conn)
