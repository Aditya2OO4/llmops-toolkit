"""U5: /api/v1/apps/{app}/ai and /api/v1/apps/{app}/series."""

from __future__ import annotations

import pytest

from llmops_server.api_ui.models_ai import AiUsage, Series
from tests.insights_helpers import NOW, http, llm, send

DAY = 86_400


def call(ts: float, model: str, version: str, cost: float, error: str | None = None, **kw) -> dict:
    return {**llm(ts, cost=cost, error=error, **kw), "model": model, "prompt_version": version}


def seed(client) -> dict:
    """Two models, prompt v1 then v2 (v2 starts 20 minutes ago); one request made two AI calls."""
    client.app.state.clock = lambda: NOW
    events = [call(NOW - 3000 + i * 60, "fake-model", "v1", 0.001) for i in range(10)]
    events += [call(NOW - 1200 + i * 60, "fake-judge", "v2", 0.003) for i in range(5)]
    events += [call(NOW - 600, "fake-judge", "v2", 0.003, error="timeout")]
    req = http(NOW - 300, "/apply", 200, 900)
    events += [req]
    events += [{**call(NOW - 299, "fake-judge", "v2", 0.01), "trace_id": req["trace_id"]}]
    events += [{**call(NOW - 298, "fake-model", "v2", 0.002), "trace_id": req["trace_id"]}]
    send(client, events)
    return {"trace": req["trace_id"], "total": 10 * 0.001 + 6 * 0.003 + 0.012, "calls": 18}


def test_ai_usage_breakdowns_equal_the_raw_calls(client):
    want = seed(client)
    resp = client.get("/api/v1/apps/shop/ai?env=test&range=1h")
    assert resp.headers["cache-control"] == "no-store"
    ai = AiUsage.model_validate(resp.json())
    assert ai.spend.calls == want["calls"] and ai.spend.cost_usd == pytest.approx(want["total"])
    models = {g.name: g for g in ai.by_model}
    assert [g.name for g in ai.by_model] == ["fake-judge", "fake-model"]  # most expensive first
    assert models["fake-judge"].calls == 7 and models["fake-judge"].cost_usd == pytest.approx(0.028)
    assert models["fake-judge"].failed == 1 and models["fake-judge"].provider == "groq"
    assert models["fake-model"].calls == 11 and models["fake-model"].cost_usd == pytest.approx(
        0.012
    )
    assert 500 <= models["fake-model"].typical_ms <= 1000 and models["fake-model"].approx
    versions = {g.name: (g.calls, round(g.cost_usd, 6)) for g in ai.by_prompt_version}
    assert versions == {"v2": (8, 0.03), "v1": (10, 0.01)}
    top = ai.expensive[0]
    assert (top.trace_id, top.what, top.calls) == (want["trace"], "POST /apply", 2)
    assert top.cost_usd == pytest.approx(0.012) and len(ai.expensive) == 5
    assert top.model == "fake-judge"  # the model that cost the most, not max() by name
    assert ai.expensive[1].what is None  # an AI call without an incoming request


def test_cost_series_sums_to_the_spend_and_marks_version_changes(client):
    want = seed(client)
    s = Series.model_validate(
        client.get("/api/v1/apps/shop/series?env=test&metric=ai_cost_usd&range=1h").json()
    )
    assert (s.unit, s.step_s, len(s.points)) == ("usd", 60, 60)
    assert sum(v for _, v in s.points) == pytest.approx(want["total"])
    assert [m.label for m in s.markers] == [
        "Prompt version v1 started being used",
        "Prompt version v2 started being used",
    ]
    assert s.markers[1].ts == (NOW - 1200) // 60 * 60
    assert s.usual is None  # no earlier days to compare with


def test_series_usual_band_needs_two_earlier_days(client):
    client.app.state.clock = lambda: NOW
    send(client, [http(NOW - 600, "/a")] + [http(NOW - DAY - 600, "/a") for _ in range(3)])
    url = "/api/v1/apps/shop/series?env=test&metric=requests&range=1h"
    assert client.get(url).json()["usual"] is None
    send(client, [http(NOW - 2 * DAY - 600, "/a")])
    s = client.get(url)
    assert s.headers["cache-control"] == "max-age=15"
    band = {ts: (lo, hi) for ts, lo, hi in s.json()["usual"]}
    assert band[(NOW - 600) // 60 * 60] == (1, 3)


def test_series_metrics_and_quality(client):
    client.app.state.clock = lambda: NOW
    send(client, [http(NOW - 120, "/a", 500, 3000), http(NOW - 120, "/a", 200, 30)])
    get = lambda m: client.get(f"/api/v1/apps/shop/series?env=test&metric={m}&range=24h").json()  # noqa: E731
    assert get("requests")["step_s"] == 1800 and sum(v for _, v in get("requests")["points"]) == 2
    assert sum(v for _, v in get("failed_requests")["points"]) == 1
    assert [v for _, v in get("slow_ms")["points"] if v is not None][0] > 1000
    assert get("quality") == {**get("quality"), "unit": "score", "points": [], "usual": None}
    bad = client.get("/api/v1/apps/shop/series?metric=latency")
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_request"


def test_ai_usage_for_an_app_without_ai(client):
    ai = client.get("/api/v1/apps/nobody/ai").json()
    assert ai["spend"]["calls"] == 0 and ai["by_model"] == [] and ai["expensive"] == []
