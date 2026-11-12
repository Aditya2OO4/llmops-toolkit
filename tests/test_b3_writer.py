"""review-1 F-002, F-007, F-020: bad rows and database outages must not lose accepted events."""

from __future__ import annotations

import time

import pytest
from sqlalchemy import exc as sa_exc

from llmops_server import metrics
from llmops_server.db import DbWriter, make_engine, migrate
from llmops_server.models import LlmCall, Task
from llmops_server.models_ui import client_rollups, logs
from llmops_server.rollups import Rollups
from llmops_server.schemas import EventRejected, parse_event, strip_nul
from tests.conftest import AUTH, make_events
from tests.test_ui_rollups import count, http_span


def sample(name: str, **labels) -> float:
    return metrics.REGISTRY.get_sample_value(name, labels) or 0.0


def dropped(worker: str = "db-writer", reason: str = "data_error") -> float:
    return sample("llmops_rows_dropped_total", worker=worker, reason=reason)


def events_of(*types: str) -> list[dict]:
    return [e for e in make_events("shop") if e["type"] in types]


def post(client, events) -> None:
    assert client.post("/v1/ingest", json=events, headers=AUTH).status_code == 202


# -- F-002: validation ------------------------------------------------------------------------


def test_nul_is_stripped_from_every_string_and_key_but_the_event_is_kept():
    log = next(e for e in make_events("shop") if e["type"] == "log")
    log |= {"msg": "a\u0000b", "logger": "x\u0000", "fields": {"k\u0000": "v\u0000"}}
    event = parse_event(log)
    assert (event.msg, event.logger, event.fields) == ("ab", "x", {"k": "v"})
    assert strip_nul({"a": ["\u0000x", 1, None, {"b\u0000": True}]}) == {
        "a": ["x", 1, None, {"b": True}]
    }


def test_page_that_is_only_nul_is_rejected_after_stripping():
    tap = {
        "type": "interaction",
        "service": "shop",
        "env": "test",
        "ts": 1.0,
        "page": "\u0000",
        "input_mode": "mouse",
    }
    with pytest.raises(EventRejected):
        parse_event(tap)


def test_ingest_stores_a_log_line_with_nul_and_the_rest_of_the_batch(client):
    events = events_of("log", "task", "llm")
    next(e for e in events if e["type"] == "log")["msg"] = "bad \u0000 byte"
    post(client, events)
    assert client.app.state.writer.flush()
    engine = client.app.state.engine
    assert count(engine, Task) == 1 and count(engine, LlmCall) == 1
    with engine.connect() as conn:
        assert conn.execute(logs.select()).mappings().one()["msg"] == "bad  byte"


@pytest.mark.parametrize("field", ["input_tokens", "output_tokens"])
def test_token_counts_above_the_cap_are_rejected(field):
    llm = next(e for e in make_events("shop") if e["type"] == "llm")
    assert parse_event(llm | {field: 10_000_000})
    with pytest.raises(EventRejected):
        parse_event(llm | {field: 2**31})


def test_retries_above_the_cap_are_rejected():
    task = next(e for e in make_events("shop") if e["type"] == "task")
    with pytest.raises(EventRejected):
        parse_event(task | {"retries": 2**40})


def test_negative_http_status_with_a_client_id_fits_the_three_character_column():
    span = http_span(1, -150) | {"service": "shop"}
    span["attrs"]["client.id"] = "c_0123456789ab"
    acc = Rollups()
    acc.add("spans", {**span, "start_ts": __import__("datetime").datetime(2025, 1, 1)})
    (key,) = acc.acc["client_rollups"]
    status_class = key[client_rollups.primary_key.columns.keys().index("status_class")]
    assert status_class == "0xx" and len(status_class) <= 3


# -- F-002: a refused row costs only that row -------------------------------------------------


def refuse_rows_with_msg(monkeypatch, msg: str) -> None:
    real = DbWriter.process

    def process(self, batch):
        if any(row.get("msg") == msg for _, row in batch):
            raise sa_exc.DataError("INSERT", {}, Exception("invalid byte sequence"))
        return real(self, batch)

    monkeypatch.setattr(DbWriter, "process", process)


def test_one_refused_row_does_not_take_its_batch_with_it(client, monkeypatch):
    refuse_rows_with_msg(monkeypatch, "POISON")
    events = events_of("log", "task", "llm", "eval")
    next(e for e in events if e["type"] == "log")["msg"] = "POISON"
    before = dropped()
    post(client, events)
    assert client.app.state.writer.flush()
    engine = client.app.state.engine
    assert (count(engine, Task), count(engine, LlmCall), count(engine, logs)) == (1, 1, 0)
    assert dropped() == before + 1


# -- F-007: an outage keeps the batch ---------------------------------------------------------


def outage_for(monkeypatch, seconds: float) -> None:
    real, until = DbWriter.process, time.monotonic() + seconds

    def process(self, batch):
        if time.monotonic() < until:
            raise sa_exc.OperationalError("INSERT", {}, Exception("server closed the connection"))
        return real(self, batch)

    monkeypatch.setattr(DbWriter, "process", process)


def test_events_accepted_during_a_database_outage_are_stored_when_it_returns(client, monkeypatch):
    writer = client.app.state.writer
    writer.retry_max_s = 0.05
    outage_for(monkeypatch, 2.5)  # longer than the old 3 tries (about 1.5 s)
    before = dropped(reason="error") + dropped()
    post(client, events_of("task", "llm"))
    assert not writer.flush(timeout=0.3)  # still waiting for the database, not dropped
    assert writer.flush(timeout=10)
    engine = client.app.state.engine
    assert (count(engine, Task), count(engine, LlmCall)) == (1, 1)
    assert dropped(reason="error") + dropped() == before


def test_a_long_outage_fills_the_queue_so_ingest_can_answer_429(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'w.db'}"
    migrate(url)
    writer = DbWriter(make_engine(url), max_queue=20)
    writer.retry_max_s = 0.05
    outage_for(monkeypatch, 3600)
    writer.start()
    try:
        row = ("tasks", {"service": "shop", "env": "test"})
        assert writer.submit(row)
        time.sleep(0.3)  # the worker now holds that batch and is retrying it
        accepted = [writer.submit(row) for _ in range(30)]
        time.sleep(0.2)
        assert writer.overloaded and accepted.count(False) >= 10
        assert sample("llmops_queue_depth", worker="db-writer") >= 18
    finally:
        monkeypatch.undo()
        writer._stop.set()


def test_rows_refused_because_the_queue_is_full_are_counted(tmp_path):
    url = f"sqlite:///{tmp_path / 'q.db'}"
    migrate(url)
    writer = DbWriter(make_engine(url), max_queue=1)  # not started: nothing drains it
    before = dropped(reason="queue_full")
    assert writer.submit(("tasks", {})) and not writer.submit(("tasks", {}))
    assert dropped(reason="queue_full") == before + 1


def test_shutdown_during_an_outage_reports_the_rows_it_cannot_store(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 's.db'}"
    migrate(url)
    writer = DbWriter(make_engine(url), max_queue=100)
    writer.retry_max_s = 0.05
    outage_for(monkeypatch, 3600)
    writer.start()
    writer.submit(("tasks", {"service": "shop", "env": "test"}))
    time.sleep(0.2)
    before = dropped(reason="shutdown")
    writer.stop(timeout=5)
    assert dropped(reason="shutdown") == before + 1
