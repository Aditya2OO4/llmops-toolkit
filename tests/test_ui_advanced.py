"""U7: GET /api/v1/advanced and the Loki push pausing while Loki is not running (core mode)."""

from __future__ import annotations

import logging

import httpx

from llmops_server.api_ui import advanced
from llmops_server.loki import LokiClient
from llmops_server.schemas import LogEvent


def fake_tools(monkeypatch, answers: dict[str, int | None]) -> list[str]:
    """answers: host -> HTTP status, or None for "connection refused"."""
    asked: list[str] = []

    def get(url: str, timeout: float):
        asked.append(url)
        host = httpx.URL(url).host
        if answers.get(host) is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(answers[host])

    monkeypatch.setattr(advanced.httpx, "get", get)
    return asked


def test_core_mode_tools_not_running_and_no_grafana_link(client, monkeypatch):
    asked = fake_tools(monkeypatch, {})
    s = client.app.state.settings
    s.prometheus_url, s.grafana_url = "http://prometheus:9090", "http://grafana:3000"
    resp = client.get("/api/v1/advanced")
    assert resp.status_code == 200 and resp.headers["cache-control"] == "no-store"
    body = resp.json()
    states = {c["name"]: (c["state"], c["optional"]) for c in body["components"]}
    assert states == {
        "database": ("ok", False),
        "loki": ("not_running", True),
        "prometheus": ("not_running", True),
        "grafana": ("not_running", True),
    }
    assert [link["kind"] for link in body["links"]] == ["metrics", "api_docs"]
    assert body["links"][0]["url"].endswith("/metrics") and body["version"]
    assert sorted(asked) == [
        "http://grafana:3000/api/health",
        "http://loki.test/ready",
        "http://prometheus:9090/-/healthy",
    ]


def test_advanced_mode_links_grafana_by_its_public_address(client, monkeypatch):
    fake_tools(monkeypatch, {"loki.test": 200, "prometheus": 503, "grafana": 200})
    s = client.app.state.settings
    s.prometheus_url, s.grafana_url = "http://prometheus:9090", "http://grafana:3000"
    s.grafana_public_url = "http://127.0.0.1:3300/"
    body = client.get("/api/v1/advanced").json()
    states = {c["name"]: (c["state"], c["detail"]) for c in body["components"]}
    assert states["loki"] == ("ok", None) and states["prometheus"] == ("down", "HTTP 503")
    assert body["links"][0] == {"kind": "grafana", "url": "http://127.0.0.1:3300"}


def test_unset_tools_are_not_configured_and_results_are_cached(client, monkeypatch):
    asked = fake_tools(monkeypatch, {"loki.test": 200})
    first = client.get("/api/v1/advanced").json()
    client.get("/api/v1/advanced")
    names = {c["name"]: c["state"] for c in first["components"]}
    assert names["prometheus"] == names["grafana"] == "not_configured"
    assert asked == ["http://loki.test/ready"]  # the second call came from the 10 s cache


def event(i: int) -> LogEvent:
    return LogEvent.model_validate(
        {
            "type": "log",
            "service": "shop",
            "env": "test",
            "ts": 1_760_000_000.0 + i,
            "level": "INFO",
            "logger": "app",
            "msg": f"line {i}",
            "trace_id": None,
            "span_id": None,
            "fields": {},
        }
    )


def test_loki_push_pauses_quietly_while_loki_is_not_running(caplog):
    caplog.set_level(logging.INFO, logger="llmops_server.loki")
    calls: list[int] = []
    up = {"value": False}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if not up["value"]:
            raise httpx.ConnectError("name does not resolve")
        return httpx.Response(204)

    loki = LokiClient(
        "http://loki:3100", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    loki.process([event(1)])  # does not raise: no retries, no error log
    loki.process([event(2)])  # paused: not even tried
    assert len(calls) == 1 and loki.paused_until > 0
    assert [r.levelname for r in caplog.records] == ["INFO"]  # one line per outage, not per batch
    up["value"], loki.paused_until = True, 1.0  # the pause is over and Loki started
    loki.process([event(3)])
    assert len(calls) == 2 and loki.paused_until == 0.0


def test_ui_assets_and_api_are_gzipped_when_asked(client):
    big = client.get("/api/v1/advanced", headers={"Accept-Encoding": "gzip"})
    assert big.status_code == 200  # small JSON: below the 1 KB threshold, sent as is
    resp = client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert resp.headers.get("content-encoding") == "gzip"
    plain = client.get("/openapi.json", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
