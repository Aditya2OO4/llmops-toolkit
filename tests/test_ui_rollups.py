"""U0: rollups at ingest equal the raw tables; backfill is idempotent; logs copy; retention."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from llmops_server import backfill as bf
from llmops_server import retention
from llmops_server.config import ServerSettings
from llmops_server.db import make_engine, migrate
from llmops_server.main import create_app
from llmops_server.models import LlmCall, Span
from llmops_server.models_ui import ROUTE_INT, logs, minute_rollups, model_rollups, route_rollups
from llmops_server.rollups import ROUTE_LIMIT, Rollups, RouteCap, bucket, minute
from tests.conftest import AUTH, make_events

T0 = 1_760_000_000.0


def http_span(i: int, status: int = 200, dur: float = 40.0, route: str = "/apply") -> dict:
    return {
        "type": "span",
        "service": "shop",
        "env": "test",
        "trace_id": f"{i:032x}",
        "span_id": f"{i:016x}",
        "parent_id": None,
        "name": f"POST {route}",
        "kind": "http_server",
        "start_ts": T0 + i,
        "duration_ms": dur,
        "status": "ok" if status < 500 else "error",
        "attrs": {"http.route": route, "http.method": "POST", "http.status": status},
    }


def post(client, events) -> None:
    assert client.post("/v1/ingest", json=events, headers=AUTH).status_code == 202
    assert client.app.state.writer.flush()


def rollup_sum(engine, table, col, **where):
    stmt = select(func.coalesce(func.sum(table.c[col]), 0))
    for k, v in where.items():
        stmt = stmt.where(table.c[k] == v)
    with engine.connect() as conn:
        return conn.execute(stmt).scalar_one()


def count(engine, model) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model)).scalar_one()


def test_bucket_and_minute_helpers():
    assert bucket((5, 10), 5) == 0 and bucket((5, 10), 5.1) == 1 and bucket((5, 10), 11) == 2
    naive = datetime(2025, 10, 9, 8, 53, 20, 5)
    assert minute(naive) == datetime(2025, 10, 9, 8, 53, tzinfo=timezone.utc)


def test_ingest_rollups_match_raw_tables(client, service):
    events = make_events(service) + [http_span(i, 500 if i % 4 == 0 else 200) for i in range(1, 9)]
    for e in events:
        e["service"] = service
    post(client, events)
    engine = client.app.state.engine
    assert rollup_sum(engine, minute_rollups, "requests", service=service) == 9
    assert rollup_sum(engine, minute_rollups, "failed_5xx", service=service) == 2
    assert rollup_sum(engine, route_rollups, "requests", service=service, route="/apply") == 9
    assert rollup_sum(engine, minute_rollups, "llm_calls", service=service) == 1
    assert rollup_sum(engine, model_rollups, "input_tokens", prompt_version="v3") == 812
    assert abs(rollup_sum(engine, minute_rollups, "cost_usd", service=service) - 0.00041) < 1e-9
    assert rollup_sum(engine, minute_rollups, "tasks_ok", service=service) == 1
    # span x9, llm, log, task, eval = 13 stored events (queue events are metrics only)
    assert rollup_sum(engine, minute_rollups, "events", service=service) == 13
    assert count(engine, logs) == 1


def test_retried_batch_is_not_double_counted(client):
    batch = [http_span(1), http_span(2)]
    post(client, batch)
    post(client, copy.deepcopy(batch))  # SDK retry: same span ids
    engine = client.app.state.engine
    assert count(engine, Span) == 2
    assert rollup_sum(engine, minute_rollups, "requests") == 2


def test_retry_in_the_same_writer_batch_is_counted_once(client):
    """A retry that arrives before the writer flushes shares the batch with the original."""
    post(client, [http_span(1), http_span(2), http_span(1)])
    engine = client.app.state.engine
    assert count(engine, Span) == 2
    assert rollup_sum(engine, minute_rollups, "requests") == 2


def test_backfill_rebuilds_the_same_totals_and_is_idempotent(client, service):
    events = make_events(service) + [http_span(i, 503 if i == 3 else 200) for i in range(1, 6)]
    post(client, events)
    engine = client.app.state.engine
    before = {c: rollup_sum(engine, minute_rollups, c) for c in ("events", "requests", "h03")}
    for _ in range(2):
        counts = bf.backfill(engine)
        after = {c: rollup_sum(engine, minute_rollups, c) for c in before}
        assert after == before
    assert counts["spans"] == count(engine, Span) and counts["llm_calls"] == count(engine, LlmCall)


def test_startup_backfill_fills_empty_rollups(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    migrate(url)
    engine = make_engine(url)
    with engine.begin() as conn:  # raw rows written before the UI existed: rollups empty
        row = {**http_span(1), "start_ts": datetime.fromtimestamp(T0, timezone.utc)}
        row.pop("type")
        conn.execute(Span.__table__.insert(), row)
    assert not bf.has_rollups(engine) and bf.has_raw(engine)
    settings = ServerSettings(db_url=url, api_key="k", retention_interval_s=0)
    with TestClient(create_app(settings, loki_transport=httpx.MockTransport(httpx.Response))):
        pass
    assert rollup_sum(engine, minute_rollups, "requests") == 1


def test_route_cap_collapses_extras_and_survives_restart():
    cap = RouteCap()
    routes = [cap("svc", f"/r{i}") for i in range(ROUTE_LIMIT + 5)]
    assert routes.count("other") == 5 and cap("svc", "/r0") == "/r0"
    restarted = RouteCap(lambda svc: [f"/r{i}" for i in range(ROUTE_LIMIT)])
    assert restarted("svc", "/new") == "other" and restarted("svc", "/r7") == "/r7"
    assert restarted("svc", "unknown") == "unknown"


def test_route_rollup_has_every_counter():
    acc = Rollups()
    row = {**http_span(1, 500, dur=3000), "start_ts": datetime.fromtimestamp(T0, timezone.utc)}
    acc.add("spans", row)
    (cell,) = acc.acc["route_rollups"].values()
    assert set(cell) <= set(ROUTE_INT) and cell["failed_5xx"] == 1 and cell["h09"] == 1


def test_purge_ui_deletes_old_logs_and_rollups(client, service):
    post(client, make_events(service))
    engine = client.app.state.engine
    now = datetime.fromtimestamp(T0, timezone.utc)
    assert retention.purge_ui(engine, 7, 90, now=now) == {
        "logs": 0,
        "minute_rollups": 0,
        "route_rollups": 0,
        "model_rollups": 0,
        "client_rollups": 0,
        "interactions": 0,
        "notifications": 0,
        "step_rollups": 0,
        "step_edges": 0,
        "steps": 0,
        "insights": 0,
    }
    later = now + timedelta(days=8)
    counts = retention.purge_ui(engine, 7, 90, now=later)
    assert counts["logs"] == 1 and counts["minute_rollups"] == 0
    counts = retention.purge_ui(engine, 7, 90, now=now + timedelta(days=91))
    assert counts["minute_rollups"] >= 1 and counts["model_rollups"] == 1


def test_backfill_streaming_does_not_change_the_connection(client):
    """Regression (CI, PostgreSQL): yield_per set on the connection turned the rollup INSERTs into
    server-side cursors ("DECLARE ... CURSOR FOR INSERT"). It must apply to the read only."""
    engine = client.app.state.engine
    with engine.connect() as conn:
        list(bf._rows(conn, select(Span.__table__)))
        assert "yield_per" not in conn.get_execution_options()
