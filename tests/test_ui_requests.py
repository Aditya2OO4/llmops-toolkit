"""U4: requests list and request story (/api/v1/apps/{app}/requests, /api/v1/requests/{id})."""

from __future__ import annotations

import pytest

from llmops_server.api_ui.models_requests import RequestsResponse, RequestStory
from tests.insights_helpers import NOW, ai_step, http, llm, log, send

T = NOW - 600  # the story starts 10 minutes ago


def story_events() -> tuple[str, list[dict]]:
    """POST /apply: 2.4 s in total, 2.1 s of it waiting for the AI, a DB lookup, three logs."""
    root = http(T, "/apply", 200, 2400)
    tid = root["trace_id"]
    db = {**ai_step(root, 30), "kind": "db", "name": "SELECT resumes", "start_ts": T + 0.1}
    ai = {**ai_step(root, 2100), "start_ts": T + 0.2}
    call = {
        **llm(T + 2.3, cost=0.0004, tokens=812),
        "trace_id": tid,
        "span_id": ai["span_id"],
        "output_tokens": 240,
        "latency_ms": 2100,
    }
    logs = [
        {**log(T + dt_, msg, level), "trace_id": tid, "span_id": root["span_id"]}
        for dt_, msg, level in [
            (0.05, "scoring resume", "INFO"),
            (1.08, "asked groq", "INFO"),
            (2.35, "slow answer", "WARNING"),
        ]
    ]
    return tid, [root, db, ai, call, *logs]


def test_story_headline_steps_logs_and_raw(client):
    client.app.state.clock = lambda: NOW
    tid, events = story_events()
    send(client, events)
    resp = client.get(f"/api/v1/requests/{tid}")
    assert resp.status_code == 200 and resp.headers["cache-control"] == "no-store"
    s = RequestStory.model_validate(resp.json())
    assert (s.app, s.env, s.outcome, s.total_ms) == ("shop", "test", "ok", 2400)
    assert s.http.model_dump() == {"method": "POST", "route": "/apply", "status": 200}
    assert s.headline.ai_ms == 2100 and s.headline.ai_share == pytest.approx(0.875)
    assert (s.headline.provider, s.headline.model) == ("groq", "llama-3.3-70b")
    assert s.ai.model_dump() == {
        "calls": 1,
        "input_tokens": 812,
        "output_tokens": 240,
        "cost_usd": 0.0004,
    }
    assert [(st.label, st.detail) for st in s.steps] == [
        ("Your app received the request", "POST /apply"),
        ("Looked something up in the database", "SELECT resumes"),
        ("Asked the AI model", "llama-3.3-70b: 812 tokens in, 240 out, $0.0004"),
    ]
    assert [round(st.offset_ms) for st in s.steps] == [0, 100, 200]
    assert [(round(lg.offset_ms), lg.level, lg.message) for lg in s.logs] == [
        (50, "INFO", "scoring resume"),
        (1080, "INFO", "asked groq"),
        (2350, "WARNING", "slow answer"),
    ]
    assert len(s.raw.spans) == 3 and {sp["trace_id"] for sp in s.raw.spans} == {tid}


def test_story_of_a_failed_request_without_ai(client):
    root = http(T, "/apply", 503, 120)
    send(client, [root])
    s = client.get(f"/api/v1/requests/{root['trace_id'].upper()}").json()
    assert s["outcome"] == "failed" and s["http"]["status"] == 503
    assert s["headline"] == {"ai_ms": 0, "ai_share": 0, "model": None, "provider": None}
    assert s["logs"] == [] and s["ai"]["calls"] == 0


def test_story_errors(client):
    bad = client.get("/api/v1/requests/not-an-id").json()
    assert bad["error"]["code"] == "bad_request" and "32 characters" in bad["error"]["message"]
    gone = client.get(f"/api/v1/requests/{'a' * 32}")
    assert gone.status_code == 404 and "kept for 7 days" in gone.json()["error"]["message"]


def seed_list(client) -> None:
    client.app.state.clock = lambda: NOW
    events = [
        http(NOW - 900 + i * 10, "/apply", 500 if i % 4 == 0 else 200, 100 + i * 10)
        for i in range(12)
    ]
    events += [http(NOW - 300, "/search", 200, 5000)]
    call = {**llm(NOW - 299, cost=0.002), "trace_id": events[-1]["trace_id"]}
    send(client, [*events, call, http(NOW - 2 * 86400, "/apply", 500, 50)])  # outside 24 h


def test_requests_tabs(client):
    seed_list(client)

    def get(q):
        return RequestsResponse.model_validate(client.get(f"/api/v1/apps/shop/requests?{q}").json())

    failed = get("env=test")  # failed is the default tab
    assert failed.total == 3 and all(
        r.outcome == "failed" and r.status == 500 for r in failed.items
    )
    assert [r.ts for r in failed.items] == sorted((r.ts for r in failed.items), reverse=True)
    slowest = get("env=test&tab=slowest")
    assert slowest.total == 13 and slowest.items[0].route == "/search"
    assert (slowest.items[0].ai_calls, slowest.items[0].ai_cost_usd) == (1, 0.002)
    assert slowest.items[1].ai_cost_usd is None  # no AI calls: no cost, not "$0"
    recent = get("env=test&tab=recent&limit=5")
    assert (
        len(recent.items) == 5 and recent.next_cursor == "5" and recent.items[0].route == "/search"
    )
    page2 = get("env=test&tab=recent&limit=5&cursor=5")
    assert {r.trace_id for r in page2.items}.isdisjoint({r.trace_id for r in recent.items})
    assert get("env=test&tab=recent&route=/search").total == 1
    assert get("env=test&tab=recent&range=7d").total == 14
    assert get("env=test&tab=recent&route=/a_p%25").total == 0  # LIKE wildcards are escaped


@pytest.mark.parametrize("bad", ["tab=all", "limit=0", "cursor=x", "range=2d"])
def test_requests_validation(client, bad):
    body = client.get(f"/api/v1/apps/shop/requests?{bad}")
    assert body.status_code == 400 and body.json()["error"]["code"] == "bad_request"


def test_story_ai_time_counts_only_time_inside_the_request(client):
    """An online-eval judge joins the trace after the response; overlapping calls count once."""
    client.app.state.clock = lambda: NOW
    tid, events = story_events()
    root = events[0]
    late_judge = {**ai_step(root, 1500), "start_ts": T + 3.4}  # the request ended at T + 2.4
    overlap = {**ai_step(root, 1000), "start_ts": T + 0.5}  # inside the 2.1 s call
    send(client, [*events, late_judge, overlap])
    s = RequestStory.model_validate(client.get(f"/api/v1/requests/{tid}").json())
    assert s.headline.ai_ms == 2100 and s.headline.ai_share == pytest.approx(0.875)
