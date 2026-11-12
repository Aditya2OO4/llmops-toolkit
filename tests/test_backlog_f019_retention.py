"""review-1 F-019: retention deletes in chunks, removes future-dated rows, purges notifications."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from llmops_server import retention
from llmops_server.db import make_engine, migrate
from llmops_server.models import Task
from llmops_server.models_ui import notifications
from llmops_server.routing import _dt

NOW = datetime(2026, 10, 17, tzinfo=timezone.utc)


def db(tmp_path):
    url = f"sqlite:///{tmp_path / 'r.db'}"
    migrate(url)
    return make_engine(url)


def add_tasks(engine, when: list[datetime]) -> None:
    rows = [
        {"service": "s", "env": "e", "task": "t", "state": "success", "duration_ms": 1.0,
         "retries": 0, "queue": "q", "trace_id": None, "ts": ts}
        for ts in when
    ]  # fmt: skip
    with engine.begin() as conn:
        conn.execute(Task.__table__.insert(), rows)


def count(engine, table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


def test_delete_chunked_uses_several_short_transactions(tmp_path, monkeypatch):
    engine = db(tmp_path)
    add_tasks(engine, [NOW - timedelta(days=200)] * 25 + [NOW])
    begins = []
    real_begin = engine.begin
    monkeypatch.setattr(engine, "begin", lambda: begins.append(1) or real_begin())
    n = retention.delete_chunked(
        engine, Task.__table__, lambda t: t.c.ts < NOW - timedelta(days=90), 10
    )
    assert n == 25 and count(engine, Task.__table__) == 1
    assert len(begins) == 3  # 10 + 10 + 5: the last chunk is short, so the loop ends


def test_exact_multiple_of_the_chunk_needs_one_more_empty_round(tmp_path):
    engine = db(tmp_path)
    add_tasks(engine, [NOW - timedelta(days=200)] * 20)
    n = retention.delete_chunked(engine, Task.__table__, lambda t: t.c.ts < NOW, 10)
    assert n == 20 and count(engine, Task.__table__) == 0


def test_rows_dated_far_in_the_future_are_purged_too(tmp_path):
    engine = db(tmp_path)
    add_tasks(engine, [NOW + timedelta(days=400), NOW + timedelta(hours=2), NOW])
    counts = retention.purge(engine, 7, 90, now=NOW)
    assert counts["tasks"] == 1  # only the one more than a day ahead
    assert count(engine, Task.__table__) == 2


def test_notifications_are_purged_with_the_rollups(tmp_path):
    engine = db(tmp_path)
    row = {"service": "s", "env": "e", "insight_id": None, "channel": "webhook", "kind": "test",
           "status": "sent", "error": ""}  # fmt: skip
    with engine.begin() as conn:
        conn.execute(
            notifications.insert(),
            [{**row, "ts": NOW - timedelta(days=120)}, {**row, "ts": NOW - timedelta(days=1)}],
        )
    counts = retention.purge_ui(engine, 7, 90, now=NOW)
    assert counts["notifications"] == 1 and count(engine, notifications) == 1


def test_event_timestamps_in_the_future_are_clamped_at_ingest():
    now = time.time()
    assert _dt(now + 10 * 86400).timestamp() < now + 400  # at most a few minutes ahead
    assert abs(_dt(now - 3600).timestamp() - (now - 3600)) < 1  # the past is left alone


def test_a_failed_run_is_retried_after_minutes_not_a_whole_interval(tmp_path, monkeypatch):
    engine = db(tmp_path)
    waits: list[float] = []

    def boom(*a, **k):
        raise RuntimeError("database restarting")

    monkeypatch.setattr(retention, "purge", boom)
    job = retention.RetentionJob(engine, 7, 90, interval_s=86_400)
    monkeypatch.setattr(job._stop, "wait", lambda t: waits.append(t) or job._stop.set())
    job._loop()
    assert waits == [retention.RETRY_S] and retention.RETRY_S < 86_400


def test_a_good_run_waits_the_full_interval(tmp_path, monkeypatch):
    engine = db(tmp_path)
    waits: list[float] = []
    job = retention.RetentionJob(engine, 7, 90, interval_s=1234)
    monkeypatch.setattr(job._stop, "wait", lambda t: waits.append(t) or job._stop.set())
    job._loop()
    assert waits == [1234]
