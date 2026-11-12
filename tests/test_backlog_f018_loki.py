"""review-1 F-018: a full or failing Loki queue never makes ingest answer 429."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from llmops_server import metrics
from llmops_server.config import ServerSettings
from llmops_server.loki import LokiClient
from llmops_server.main import create_app
from llmops_server.models_ui import logs
from tests.conftest import API_KEY, AUTH, make_events
from tests.test_ui_rollups import count


def test_full_loki_queue_does_not_block_spans_llm_events_or_logs_in_postgres(client, monkeypatch):
    monkeypatch.setattr(LokiClient, "overloaded", property(lambda self: True))
    monkeypatch.setattr(LokiClient, "submit", lambda self, item: False)  # queue full
    r = client.post("/v1/ingest", json=make_events("shop"), headers=AUTH)
    assert r.status_code == 202 and r.json()["accepted"] >= 5
    assert client.app.state.writer.flush()
    assert count(client.app.state.engine, logs) == 1  # the log line is still in PostgreSQL


def test_loki_http_errors_are_given_up_after_two_tries_and_counted(tmp_path):
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500)

    cfg = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'l.db'}",
        loki_url="http://loki.test",
        api_key=API_KEY,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
    )
    before = (
        metrics.REGISTRY.get_sample_value(
            "llmops_rows_dropped_total", {"worker": "loki-push", "reason": "error"}
        )
        or 0.0
    )
    app = create_app(cfg, loki_transport=httpx.MockTransport(handler))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        c.post("/v1/ingest", json=make_events("shop"), headers=AUTH)
        assert c.app.state.loki.flush(timeout=10)
    assert len(calls) == 2
    after = metrics.REGISTRY.get_sample_value(
        "llmops_rows_dropped_total", {"worker": "loki-push", "reason": "error"}
    )
    assert after == before + 1
