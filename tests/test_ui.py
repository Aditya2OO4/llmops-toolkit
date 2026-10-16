from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from llmops_server import ui
from llmops_server.ui_view import epoch, waterfall
from tests.conftest import AUTH

TRACE = "ab" * 16
ROOT, LLM_SPAN, CLIENT, ORPHAN = "1" * 16, "2" * 16, "3" * 16, "4" * 16
T0 = 1_760_000_000.0


def span(span_id, parent, name, kind, start, dur, status="ok", attrs=None) -> dict:
    return {
        "type": "span",
        "service": "svc",
        "env": "test",
        "trace_id": TRACE,
        "span_id": span_id,
        "parent_id": parent,
        "name": name,
        "kind": kind,
        "start_ts": T0 + start,
        "duration_ms": dur,
        "status": status,
        "attrs": attrs or {},
    }


def trace_events() -> list[dict]:
    http_attrs = {"http.route": "/ask", "http.method": "GET", "http.status": 200}
    return [
        span(ROOT, None, "GET /ask", "http_server", 0, 1000, attrs=http_attrs),
        span(
            LLM_SPAN,
            ROOT,
            "llm fake/fake-model",
            "llm",
            0.1,
            800,
            "error",
            {"note": "<script>alert(1)</script>"},
        ),
        span(CLIENT, LLM_SPAN, "POST llm.test", "http_client", 0.15, 700),
        span(ORPHAN, "f" * 16, "remote child", "internal", 0.5, 10),  # parent not in trace
        {
            "type": "llm",
            "service": "svc",
            "env": "test",
            "ts": T0 + 0.9,
            "trace_id": TRACE,
            "span_id": LLM_SPAN,
            "provider": "fake",
            "model": "fake-model",
            "prompt_version": "v7",
            "input_tokens": 3,
            "output_tokens": 5,
            "cost_usd": 0.000013,
            "latency_ms": 800,
            "ttft_ms": 210,
            "streaming": True,
            "error": "rate_limit",
        },
    ]


@pytest.fixture
def stored(client):
    resp = client.post("/v1/ingest", content=json.dumps(trace_events()), headers=AUTH)
    assert resp.json()["accepted"] == 5
    client.app.state.writer.flush()
    return client


def fake_logs(entries, error=None):
    return lambda loki_url, trace_id, start, end: (entries, error)


LOG = {
    "ts": T0 + 0.2,
    "level": "ERROR",
    "service": "svc",
    "logger": "app",
    "msg": "boom <b>bold</b>",
    "span_id": LLM_SPAN,
    "fields": {},
}


def test_page_shows_spans_llm_calls_and_logs(stored, monkeypatch):
    monkeypatch.setattr(ui, "fetch_logs", fake_logs([LOG]))
    html = stored.get(f"/ui/traces/{TRACE}").text
    assert html.count("data-span=") == 4 and html.count("data-llm-call=") == 1
    assert html.count("data-log") == 1
    for text in (
        "GET /ask",
        "llm fake/fake-model",
        "POST llm.test",
        "fake/fake-model",
        "v7",
        "3 / 5",
        "rate_limit",
        "210 ms",
    ):
        assert text in html, text
    # waterfall order: root, llm, client (depth-first), then the orphan as a second root
    order = [html.index(f'data-span="{s}"') for s in (ROOT, LLM_SPAN, CLIENT, ORPHAN)]
    assert order == sorted(order)
    assert "padding-left: 32px" in html  # client span is two levels deep


def test_user_content_is_escaped(stored, monkeypatch):
    monkeypatch.setattr(ui, "fetch_logs", fake_logs([LOG]))
    html = stored.get(f"/ui/traces/{TRACE}").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    assert "<b>bold</b>" not in html and "&lt;b&gt;bold&lt;/b&gt;" in html


def test_loki_down_still_renders_with_notice(stored, monkeypatch):
    monkeypatch.setattr(ui, "fetch_logs", fake_logs([], "Logs unavailable: Loki query failed"))
    resp = stored.get(f"/ui/traces/{TRACE}")
    assert resp.status_code == 200 and "Logs unavailable" in resp.text
    assert resp.text.count("data-span=") == 4


def test_unknown_and_invalid_trace_ids(client):
    assert client.get(f"/ui/traces/{'0' * 32}").status_code == 404
    bad = client.get("/ui/traces/not-a-trace")
    assert bad.status_code == 400 and "not a 32-character hex" in bad.text
    assert client.get(f"/ui/traces/{TRACE.upper()}").status_code == 404  # normalised, not found


def test_fetch_logs_queries_loki_and_filters_exactly(monkeypatch):
    other = "cd" * 16
    lines = [
        json.dumps(
            {"trace_id": TRACE, "span_id": ROOT, "logger": "a", "msg": "mine", "fields": {}}
        ),
        json.dumps({"trace_id": other, "msg": f"mentions {TRACE} but is another trace"}),
        "not json",
    ]
    seen = {}

    def fake_get(url, params, timeout):
        seen.update(url=url, params=params)
        values = [[str(int((T0 + i) * 1e9)), line] for i, line in enumerate(lines)]
        data = {
            "data": {"result": [{"stream": {"service": "svc", "level": "INFO"}, "values": values}]}
        }
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    monkeypatch.setattr(ui.httpx, "get", fake_get)
    logs, err = ui.fetch_logs("http://loki:3100", TRACE, T0, T0 + 1)
    assert err is None and [entry["msg"] for entry in logs] == ["mine"]
    assert seen["url"] == "http://loki:3100/loki/api/v1/query_range"
    assert TRACE in seen["params"]["query"]
    assert int(seen["params"]["start"]) < int(T0 * 1e9) < int(seen["params"]["end"])


def test_fetch_logs_handles_errors(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ui.httpx, "get", boom)
    logs, err = ui.fetch_logs("http://loki:3100", TRACE, T0, T0)
    assert logs == [] and "ConnectError" in err
    assert ui.fetch_logs("", TRACE, T0, T0)[1].startswith("Loki is not configured")


def test_waterfall_math_and_naive_datetimes():
    naive = datetime(2026, 1, 1, 0, 0, 0)
    assert epoch(naive) == datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
    spans = [
        {"span_id": "a", "parent_id": None, "start_ts": 100.0, "duration_ms": 1000, "name": "a"},
        {"span_id": "b", "parent_id": "a", "start_ts": 100.5, "duration_ms": 0, "name": "b"},
        {"span_id": "c", "parent_id": "c", "start_ts": 100.2, "duration_ms": 10, "name": "self"},
    ]
    rows, t0, total = waterfall(spans)
    assert t0 == 100.0 and total == pytest.approx(1000)
    b = next(r for r in rows if r["span_id"] == "b")
    assert b["left_pct"] == pytest.approx(50) and b["width_pct"] == 0.4 and b["depth"] == 1
    assert {r["span_id"] for r in rows} == {"a", "b", "c"}  # self-parent becomes a root
    assert waterfall([]) == ([], 0.0, 0.0)
