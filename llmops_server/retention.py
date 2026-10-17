"""Retention: delete old rows so Postgres does not grow forever.

spans older than LLMOPS_RETENTION_SPANS_DAYS (default 7); llm_calls, tasks, eval_scores older
than LLMOPS_RETENTION_DAYS (default 90), then eval_runs that have no scores left.
The server runs it every LLMOPS_RETENTION_INTERVAL_S (default daily; 0 = off). One-off / cron:
    python -m llmops_server.retention --once
"""

from __future__ import annotations

import argparse
import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, delete, exists, select

from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task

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


class RetentionJob:
    """Background thread: purge now, then every `interval_s` seconds. stop() ends it."""

    def __init__(self, engine: Engine, spans_days: float, days: float, interval_s: float) -> None:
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
                counts = purge(self.engine, self.spans_days, self.days)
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
    counts = purge(make_engine(s.db_url), s.retention_spans_days, s.retention_days)
    print(
        f"retention: spans > {s.retention_spans_days:g}d, other rows > {s.retention_days:g}d; "
        f"deleted {counts}"
    )


if __name__ == "__main__":
    main()
