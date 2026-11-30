"""The shared background-job loop (llmops_server/jobs.py) and what moved onto it."""

from __future__ import annotations

import logging
import time

import pytest

from llmops_server import jobs, locks, main, retention
from llmops_server.config import ServerSettings
from llmops_server.db import make_engine
from llmops_server.insights.evaluator import InsightsJob
from llmops_server.notify.job import NotifyJob


class Counting(jobs.PeriodicJob):
    name = "llmops-test"
    lock_key = locks.RETENTION
    failure = "test round failed: %s"

    def __init__(self, engine, interval_s, fail=False):
        super().__init__(engine, interval_s)
        self.rounds, self.fail = 0, fail

    def run_round(self) -> None:
        self.rounds += 1
        if self.fail:
            raise RuntimeError("boom")


@pytest.fixture
def engine(tmp_path):
    return make_engine(f"sqlite:///{tmp_path / 'j.db'}")


def one_loop(job: jobs.PeriodicJob, waits: list[float]) -> None:
    job._stop.wait = lambda t: waits.append(t) or job._stop.set()  # type: ignore[method-assign]
    job._loop()


def test_a_round_runs_then_waits_one_interval(engine):
    job, waits = Counting(engine, 42), []
    one_loop(job, waits)
    assert job.rounds == 1 and waits == [42]


def test_a_failed_round_is_logged_and_waits_the_interval_by_default(engine, caplog):
    job, waits = Counting(engine, 42, fail=True), []
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        one_loop(job, waits)
    assert waits == [42] and "test round failed: boom" in caplog.text


def test_retry_s_shortens_the_wait_after_a_failure(engine):
    class Retrying(Counting):
        retry_s = 5.0

    job, waits = Retrying(engine, 42, fail=True), []
    one_loop(job, waits)
    assert waits == [5.0]
    ok, waits = Retrying(engine, 42), []
    one_loop(ok, waits)
    assert waits == [42]  # a good round still waits the whole interval
    short, waits = Retrying(engine, 2, fail=True), []
    one_loop(short, waits)
    assert waits == [2]  # never longer than the interval


def test_a_round_is_skipped_when_another_process_holds_the_lock(engine, monkeypatch):
    class Busy:
        def __enter__(self):
            return False

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(locks, "advisory_lock", lambda *a, **k: Busy())
    job = Counting(engine, 42)
    one_loop(job, [])
    assert job.rounds == 0


def test_interval_zero_never_starts_and_start_stop_works(engine):
    off = Counting(engine, 0)
    off.start()
    assert not off._thread.is_alive()
    job = Counting(engine, 0.02)
    job.start()
    time.sleep(0.2)
    job.stop()
    job._thread.join(2)
    assert job.rounds >= 2 and not job._thread.is_alive()


def test_the_three_jobs_use_their_own_lock_and_interval(engine):
    cfg = ServerSettings(notify_interval_s=33)
    assert retention.RetentionJob(engine, 7, 90, 11).lock_key == locks.RETENTION
    assert InsightsJob(engine, None, 22).lock_key == locks.INSIGHTS  # type: ignore[arg-type]
    notify = NotifyJob(engine, cfg)
    assert notify.lock_key == locks.NOTIFY and notify.interval_s == 33
    assert retention.RetentionJob.retry_s == retention.RETRY_S


def test_retention_job_takes_its_ages_from_the_settings(engine):
    cfg = ServerSettings(
        retention_spans_days=3,
        retention_days=40,
        retention_logs_days=2,
        retention_rollups_days=50,
        guard_retention_days=4,
        retention_map_days=9,
        retention_interval_s=77,
    )
    job = retention.RetentionJob.from_settings(engine, cfg)
    assert job.interval_s == 77
    assert job.ages == {
        "spans_days": 3,
        "days": 40,
        "logs_days": 2,
        "rollups_days": 50,
        "guard_days": 4,
        "map_days": 9,
    }


def test_purge_all_is_the_core_purge_plus_the_ui_purge(engine, monkeypatch):
    seen = {}
    monkeypatch.setattr(retention, "purge", lambda e, spans, days: {"spans": 1})
    monkeypatch.setattr(
        retention, "purge_ui", lambda e, logs, rollups, **kw: seen.update(kw) or {"logs": 2}
    )
    assert retention.purge_all(engine, 7, 90, guard_days=5, map_days=6) == {"spans": 1, "logs": 2}
    assert seen == {"guard_days": 5, "map_days": 6}


def test_the_app_builds_its_ingest_state_once(client):
    state = client.app.state
    assert state.beacon_limiter is not None and state.beacon_budget is not None
    assert state.recent_batches is not None


def test_guard_js_is_read_from_disk_once(client):
    main._guard_js.cache_clear()
    first = client.get("/guard.js")
    second = client.get("/guard.js")
    assert first.status_code == 200 and first.text == second.text
    assert main._guard_js.cache_info().misses == 1
