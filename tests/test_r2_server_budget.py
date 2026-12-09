"""R2: the server's writer and Loki queues have a byte budget, not only a row count.

A row carries up to 32 attributes of 1 KB and a log line up to 8 KB, so 50,000 rows could hold
well over a gigabyte. Over the budget, new rows are dropped (`queue_full`) and ingest answers 429
at 90%, the same way a full queue does.
"""

from __future__ import annotations

import time

import httpx
from fastapi.testclient import TestClient

from llmops_server.config import ServerSettings
from llmops_server.db import DbWriter, make_engine, migrate
from llmops_server.loki import LokiClient
from llmops_server.main import create_app
from llmops_server.schemas import parse_event
from llmops_server.worker import estimate_size
from tests.conftest import API_KEY, AUTH, make_events
from tests.test_b3_writer import dropped, outage_for

KB = 1024


def big_row(kb: int) -> tuple[str, dict]:
    return ("spans", {"service": "shop", "attrs": {f"k{i}": "x" * KB for i in range(kb)}})


def writer(tmp_path, **kw) -> DbWriter:
    url = f"sqlite:///{tmp_path / 'b.db'}"
    migrate(url)
    return DbWriter(make_engine(url), **kw)


def test_size_estimate_follows_the_text_a_row_carries():
    small = estimate_size(("tasks", {"service": "shop", "env": "test"}))
    assert small < 512
    assert 32 * KB <= estimate_size(big_row(32)) < 34 * KB
    log = parse_event(
        next(e for e in make_events("shop") if e["type"] == "log") | {"msg": "m" * 8000}
    )
    assert 8000 <= estimate_size(log) < 9 * KB  # pydantic models are measured through their fields


def test_size_estimate_never_raises_and_stops_at_deep_nesting():
    class Odd:
        @property
        def __dict__(self):
            raise RuntimeError("no")

    assert estimate_size(Odd()) == 1024
    deep: dict = {"a": "x" * 5000}
    for _ in range(10):
        deep = {"n": deep}
    assert estimate_size(deep) < 5000  # nesting deeper than 3 levels is not walked


def test_rows_over_the_byte_budget_are_dropped_before_the_row_cap(tmp_path):
    w = writer(tmp_path, max_queue=1000, max_bytes=100 * KB)  # not started: nothing drains it
    before = dropped(reason="queue_full")
    results = [w.submit(big_row(30)) for _ in range(5)]
    assert results == [True, True, True, False, False]
    assert dropped(reason="queue_full") == before + 2
    assert w.queued_bytes <= 100 * KB
    assert w.overloaded  # 90 KB of 100: ingest would answer 429


def test_one_row_larger_than_the_whole_budget_is_dropped(tmp_path):
    w = writer(tmp_path, max_queue=10, max_bytes=8 * KB)
    assert not w.submit(big_row(16))
    assert w.submit(("tasks", {"service": "shop"})) and not w.overloaded


def test_zero_means_count_only(tmp_path):
    w = writer(tmp_path, max_queue=3, max_bytes=0)
    assert all(w.submit(big_row(32)) for _ in range(3))
    assert w.queued_bytes == 0 and not w.submit(("tasks", {}))


def test_the_budget_is_released_once_a_batch_is_stored(tmp_path):
    w = writer(tmp_path, max_queue=1000, max_bytes=200 * KB)
    w.start()
    try:
        for _ in range(5):
            assert w.submit(("tasks", {"service": "shop", "env": "test", "note": "x" * KB}))
        assert w.flush(timeout=5)
        assert w.queued_bytes == 0
    finally:
        w.stop()


def test_a_batch_held_through_an_outage_still_counts(tmp_path, monkeypatch):
    w = writer(tmp_path, max_queue=1000, max_bytes=100 * KB)
    w.retry_max_s = 0.05
    outage_for(monkeypatch, 3600)
    w.start()
    try:
        assert w.submit(big_row(60))
        time.sleep(0.3)  # the thread took the batch and keeps retrying it
        assert w._q.qsize() == 0
        assert w.queued_bytes >= 60 * KB
        assert not w.submit(big_row(60))
    finally:
        w._stop.set()  # stop first: the fake row must not reach the real insert
        monkeypatch.undo()


def test_loki_queue_has_its_own_budget():
    loki = LokiClient("http://loki.test", max_queue=1000, max_bytes=20 * KB)
    log = next(e for e in make_events("shop") if e["type"] == "log")
    event = parse_event(log | {"msg": "m" * 8000})
    assert [loki.submit(event) for _ in range(3)] == [True, True, False]
    assert dropped(worker="loki-push", reason="queue_full") >= 1


def test_settings_turn_the_budget_on_by_default_and_ingest_answers_429(tmp_path):
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 's.db'}",
        loki_url="",
        api_key=API_KEY,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        writer_queue_max_bytes=1000,
    )
    assert ServerSettings(db_url="sqlite://").writer_queue_max_bytes == 128 * KB * KB
    assert ServerSettings(db_url="sqlite://").loki_queue_max_bytes == 64 * KB * KB
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        assert app.state.writer.max_bytes == 1000
        app.state.writer._bytes = 950  # as if rows were queued: 95% of the budget
        r = c.post("/v1/ingest", json=make_events("shop"), headers=AUTH)
        assert r.status_code == 429
        app.state.writer._bytes = 0
