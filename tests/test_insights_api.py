"""U3: insights API, summary verdict from findings, and the scenario fixtures: data shaped like
each mock scenario must give exactly the findings (and the words) the mock shows."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llmops_server.api_ui.models import AppsResponse, InsightsResponse, Summary
from llmops_server.insights import config, evaluator
from tests.insights_helpers import NOW, evals, every, http, llm, send

ROOT = Path(__file__).resolve().parent.parent
APP, ENV = "job-hunter", "production"
DAY = 86_400
KW = {"app": APP, "env": ENV}


def reqs(n, span, route="/apply", failed=0, dur=40.0):
    return [
        http(ts, route, 500 if i < failed else 200, dur, **KW)
        for i, ts in enumerate(every(*span, n))
    ]


HISTORY, RECENT = (NOW - 7200, NOW - 1800), (NOW - 600, NOW)

SCENARIOS = {
    "healthy": lambda: reqs(40, HISTORY) + reqs(40, RECENT),
    "degraded": lambda: (
        reqs(40, HISTORY)
        + reqs(40, HISTORY, "/search", dur=2000)
        + reqs(50, RECENT, failed=6)
        + reqs(40, RECENT, "/search", dur=6000)
    ),
    "cost-spike": lambda: (
        reqs(40, (NOW - 10_740, NOW - 3600))
        + [llm(ts, cost=1 / 120, **KW) for ts in every(NOW - 10_740, NOW - 3540, 120)]
        + [llm(ts, cost=0.11, **KW) for ts in every(*RECENT, 11)]
    ),
    "quality-regression": lambda: (
        reqs(40, RECENT)
        + evals(NOW - 2 * DAY, "r3", "v3", 0.87, 40, **KW)
        + evals(NOW - 3 * 3600, "r4", "v4", 0.753, 40, **KW)
    ),
    "silent": lambda: reqs(40, (NOW - 3600, NOW - 47 * 60)),
}


def run(client, now: float = NOW) -> None:
    evaluator.evaluate(client.app.state.engine, config.load(), now)


def fixture_insights(name: str) -> list[dict]:
    data = json.loads((ROOT / "docs" / "ui-api-examples" / f"{name}.json").read_text("utf-8"))
    # A snoozed item in a fixture only demonstrates the snoozed state on screen; the engine never
    # snoozes on its own, so the comparison is about what needs the person now.
    return [i for i in data["insights"][APP]["open"] if i["snoozed_until"] is None]


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_scenario_fixture_has_exactly_the_engines_findings(client, name):
    client.app.state.clock = lambda: NOW
    send(client, SCENARIOS[name]())
    run(client)
    got = InsightsResponse.model_validate(
        client.get(f"/api/v1/apps/{APP}/insights?env={ENV}").json()
    ).items
    want = fixture_insights(name)
    words = ("rule_id", "severity", "title", "why_it_matters", "what_to_check", "how_decided")
    assert [{k: getattr(i, k) for k in words} for i in got] == [
        {k: i[k] for k in words} for i in want
    ]
    for g, w in zip(got, want, strict=True):
        assert g.evidence.links == [
            type(g.evidence.links[0]).model_validate(x) for x in w["evidence"]["links"]
        ]


def test_summary_verdict_and_top_three(client):
    client.app.state.clock = lambda: NOW
    send(client, SCENARIOS["degraded"]())
    run(client)
    s = Summary.model_validate(client.get(f"/api/v1/apps/{APP}/summary?env={ENV}").json())
    assert s.verdict.level == "critical"
    assert [i.rule_id for i in s.insights] == ["ERR-001", "SLOW-001"]
    assert s.verdict.top_insight_id == s.insights[0].id
    (item,) = AppsResponse.model_validate(client.get("/api/v1/apps").json()).items
    assert item.state == "critical"


def test_attention_verdict_and_ok_when_only_fyi(client):
    client.app.state.clock = lambda: NOW
    send(client, SCENARIOS["cost-spike"]())
    run(client)
    s = client.get(f"/api/v1/apps/{APP}/summary?env={ENV}").json()
    assert s["verdict"]["level"] == "attention"
    assert client.get("/api/v1/apps").json()["items"][0]["state"] == "attention"
    (finding,) = s["insights"]
    client.post(f"/api/v1/apps/{APP}/insights/{finding['id']}/snooze")
    s = client.get(f"/api/v1/apps/{APP}/summary?env={ENV}").json()
    assert (s["verdict"]["level"], s["insights"]) == ("ok", [])  # snoozed: nothing left to do


def test_silent_verdict_points_at_the_finding(client):
    client.app.state.clock = lambda: NOW
    send(client, SCENARIOS["silent"]())
    run(client)
    s = client.get(f"/api/v1/apps/{APP}/summary?env={ENV}").json()
    assert s["verdict"]["level"] == "silent" and s["verdict"]["silent_minutes"] == 47
    assert s["verdict"]["top_insight_id"] == s["insights"][0]["id"]


def test_listing_pages_and_validation(client):
    client.app.state.clock = lambda: NOW
    send(client, SCENARIOS["degraded"]())
    run(client)
    first = client.get(f"/api/v1/apps/{APP}/insights?env={ENV}&limit=1")
    assert first.headers["cache-control"] == "no-store"
    body = first.json()
    assert len(body["items"]) == 1 and body["next_cursor"] == "1"
    rest = client.get(f"/api/v1/apps/{APP}/insights?env={ENV}&limit=1&cursor=1").json()
    assert rest["items"][0]["rule_id"] == "SLOW-001" and rest["next_cursor"] is None
    assert client.get(f"/api/v1/apps/{APP}/insights?status=resolved").json()["items"] == []
    for bad in ("status=gone", "limit=0", "limit=101", "cursor=x"):
        resp = client.get(f"/api/v1/apps/{APP}/insights?{bad}")
        assert resp.status_code == 400 and resp.json()["error"]["code"] == "bad_request"
    assert client.get("/api/v1/apps/nobody/insights").json() == {"items": [], "next_cursor": None}
