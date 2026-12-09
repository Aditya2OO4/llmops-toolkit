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

from llmops_server import locks
from llmops_server.appmap.rebuild import stored_steps
from llmops_server.appmap.rollup import MapAccumulator, fetch_spans
from llmops_server.appmap.steps import StepCap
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
    engine = make_engine(url)
    try:  # a second process starting at the same time waits here, then finds nothing to do
        with locks.advisory_lock(engine, locks.MIGRATE, wait=True):
            command.upgrade(cfg, "head")
    finally:
        engine.dispose()


def _stored(table: str, row: dict) -> dict:
    """The columns of the table. An eval score also carries service/env (for the rollup only)."""
    if table == "eval_scores":
        return {k: v for k, v in row.items() if k not in ("service", "env")}
    return row


def is_outage(exc: BaseException) -> bool:
    """The database could not be reached (down, restarting, pool exhausted), as opposed to
    refusing the data. An outage keeps the batch and retries; a refusal goes row by row."""
    if isinstance(exc, (sa_exc.OperationalError, sa_exc.InterfaceError, sa_exc.TimeoutError)):
        return True
    return bool(getattr(exc, "connection_invalidated", False))


class DbWriter(BatchWorker):
    name = "db-writer"
    attempts = 1  # a refused batch is not retried as a whole: it is split into single rows

    def __init__(self, engine: Engine, max_queue: int = 50_000, max_bytes: int = 0) -> None:
        super().__init__(max_queue=max_queue, batch_size=500, flush_s=0.5, max_bytes=max_bytes)
        self.engine = engine
        self._insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}.get(engine.dialect.name)
        self._route_cap = RouteCap(self._stored_routes)
        self._step_cap = StepCap(self._stored_steps)

    def is_transient(self, exc: Exception) -> bool:
        return is_outage(exc)

    def give_up(self, batch: list[Row], exc: Exception) -> None:
        """The database refused something in this batch (F-002): store the rows one at a time so
        only the bad row is lost. Rows are still retried through an outage."""
        if len(batch) == 1:
            return self.discard(batch, exc)
        log.warning("db-writer: batch of %d refused (%s); storing row by row", len(batch), exc)
        for item in batch:
            self._process_with_retry([item], may_split=False)

    def discard(self, batch: list[Row], exc: Exception) -> None:
        self.dropped(len(batch), "data_error")
        tables = sorted({t for t, _ in batch})
        log.error(
            "db-writer: dropped %d row(s) of %s the database refused: %s", len(batch), tables, exc
        )

    def _stored_steps(self, service: str, env: str) -> list[str]:
        with self.engine.connect() as conn:
            return stored_steps(conn, service, env)

    def _record_map(self, conn, new_spans: list[dict], new_llm: list[dict]) -> None:
        """Steps, step rollups and arrows for the rows this batch inserted. A problem here must
        never cost the batch its real data: it is logged and the map misses this batch."""
        acc = MapAccumulator(self._step_cap)
        try:
            savepoint = conn.begin_nested() if conn.dialect.name == "postgresql" else None
            for s in new_spans:
                acc.add_span(s)
            acc.resolve_edges(conn, new_spans)
            wanted = [(r["trace_id"], r["span_id"]) for r in new_llm]
            unseen = [k for k in wanted if k not in acc.refs]
            acc.add_llm_rows(new_llm, fetch_spans(conn, unseen))
            if not acc.empty():
                acc.upsert(conn)
            if savepoint is not None:
                savepoint.commit()
        except Exception as exc:  # noqa: BLE001 - the map is optional; ingest is not
            if savepoint is not None:
                savepoint.rollback()
            log.warning(
                "db-writer: app map update skipped for a batch (%s: %s)", type(exc).__name__, exc
            )

    def _stored_routes(self, service: str) -> list[str]:
        stmt = select(route_rollups.c.route).where(route_rollups.c.service == service).distinct()
        with self.engine.connect() as conn:
            return list(conn.execute(stmt).scalars())

    def process(self, batch: list[Row]) -> None:
        grouped: dict[str, list[dict]] = {}
        seen_runs: set[str] = set()
        for table, row in batch:
            if table == "eval_runs":  # one row per run_id per batch
                if row["run_id"] in seen_runs:
                    continue
                seen_runs.add(row["run_id"])
            grouped.setdefault(table, []).append(row)
        rollups = Rollups(self._route_cap) if self._insert else None
        new_spans: list[dict] = []
        new_llm: list[dict] = []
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
                stored = [_stored(table, r) for r in rows]
                if self._insert is None:
                    conn.execute(model.insert(), stored)
                    continue
                stmt = self._insert(model).on_conflict_do_nothing()  # SDK retries are ignored
                dedupe = DEDUPE_KEYS.get(table)
                if dedupe:  # count only rows actually inserted, so rollups equal raw totals
                    stmt = stmt.returning(*(model.c[k] for k in dedupe))
                    inserted = {tuple(r) for r in conn.execute(stmt, stored)}
                    # A retry can land in the same batch as the original: count each key once.
                    first: dict[tuple, dict] = {}
                    for r in rows:
                        first.setdefault(tuple(r[k] for k in dedupe), r)
                    rows = [r for key, r in first.items() if key in inserted]
                else:
                    conn.execute(stmt, stored)
                if table == "spans":
                    new_spans = rows  # after the dedupe: only spans that were really inserted
                elif table == "llm_calls":
                    new_llm = rows
                for row in rows:
                    rollups.add(table, row)
            if rollups is not None and not rollups.empty():
                rollups.upsert(conn)
            if self._insert is not None and (new_spans or new_llm):
                self._record_map(conn, new_spans, new_llm)
