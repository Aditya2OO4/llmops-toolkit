"""review-1 F-017: migrations and background jobs take a PostgreSQL advisory lock."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from llmops_server import locks, retention
from llmops_server.db import make_engine


class FakeConn:
    def __init__(self, try_result: bool = True, fail_unlock: bool = False) -> None:
        self.sql: list[str] = []
        self.options: dict = {}
        self.closed = False
        self.try_result, self.fail_unlock = try_result, fail_unlock

    def execution_options(self, **kw):
        self.options = kw
        return self

    def execute(self, stmt, params=None):
        text = str(stmt)
        self.sql.append(text)
        if "unlock" in text and self.fail_unlock:
            raise RuntimeError("connection lost")
        return SimpleNamespace(scalar=lambda: self.try_result)

    def close(self):
        self.closed = True


def fake_postgres(conn: FakeConn):
    return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: conn)


def test_waiting_lock_is_taken_then_released():
    conn = FakeConn()
    with locks.advisory_lock(fake_postgres(conn), locks.MIGRATE, wait=True) as got:
        assert got is True
        assert conn.sql == ["SELECT pg_advisory_lock(:k)"]
    assert conn.sql[-1] == "SELECT pg_advisory_unlock(:k)" and conn.closed
    assert conn.options == {"isolation_level": "AUTOCOMMIT"}


def test_try_lock_held_elsewhere_yields_false_and_does_not_unlock():
    conn = FakeConn(try_result=False)
    with locks.advisory_lock(fake_postgres(conn), locks.NOTIFY) as got:
        assert got is False
    assert conn.sql == ["SELECT pg_try_advisory_lock(:k)"] and conn.closed


def test_lock_is_released_when_the_block_raises():
    conn = FakeConn()
    with pytest.raises(ValueError):
        with locks.advisory_lock(fake_postgres(conn), locks.RETENTION):
            raise ValueError("job failed")
    assert conn.sql[-1] == "SELECT pg_advisory_unlock(:k)" and conn.closed


def test_a_failed_unlock_does_not_raise():
    conn = FakeConn(fail_unlock=True)
    with locks.advisory_lock(fake_postgres(conn), locks.RETENTION) as got:
        assert got
    assert conn.closed


def test_sqlite_always_grants_the_lock(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'x.db'}")
    with locks.advisory_lock(engine, locks.MIGRATE, wait=True) as a:
        with locks.advisory_lock(engine, locks.MIGRATE) as b:
            assert a and b


def test_retention_skips_its_round_when_another_process_holds_the_lock(monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(retention, "purge", lambda *a, **k: calls.append("purge") or {})
    monkeypatch.setattr(retention, "purge_ui", lambda *a, **k: calls.append("purge_ui") or {})

    class Busy:
        def __enter__(self):
            return False

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(retention.locks, "advisory_lock", lambda *a, **k: Busy())
    job = retention.RetentionJob(make_engine(f"sqlite:///{tmp_path / 'r.db'}"), 7, 90, 0.05)
    job.start()
    time.sleep(0.3)
    job.stop()
    assert calls == []
