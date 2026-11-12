"""App map A3: the /map answer (own time, cost passed up, entries, states, ranking, limit)."""

from __future__ import annotations

import pytest

from llmops_server.api_ui import requests as story
from llmops_server.api_ui.models_map import AppMap
from llmops_server.api_ui.step_names import MAP_KIND_LABELS, STEP_NAMES
from tests.test_ui_rollups import post

P = 1_760_000_000.0 - 200  # the start of a 10-minute bucket
NOW = P + 3600 + 1800  # range 1h: the current window starts at P + 1800, the one before at P - 1800


def sp(
    n, name, kind="internal", parent=None, trace=1, at=NOW - 300, dur=10.0, status="ok", **attrs
):
    return {
        "type": "span", "service": "shop", "env": "test", "trace_id": f"{trace:032x}",
        "span_id": f"{n:016x}", "parent_id": f"{parent:016x}" if parent else None, "name": name,
        "kind": kind, "start_ts": at, "duration_ms": dur, "status": status, "attrs": attrs,
    }  # fmt: skip


def http(n, route="/a", **kw):
    attrs = {"http.route": route, "http.method": "GET", "http.status": 200}
    return sp(n, f"GET {route}", "http_server", **{**kw, **attrs})


def llm_span(n, parent=None, trace=1, fn="app.score", **kw):
    attrs = {"code.function": fn, "llm.model": "llama"}
    return sp(n, "llm groq/llama", "llm", parent=parent, trace=trace, **attrs, **kw)


def llm_event(n, cost, trace=1, at=NOW - 300):
    return {
        "type": "llm", "service": "shop", "env": "test", "ts": at, "trace_id": f"{trace:032x}",
        "span_id": f"{n:016x}", "provider": "groq", "model": "llama", "input_tokens": 10,
        "output_tokens": 5, "cost_usd": cost, "latency_ms": 60.0, "streaming": False,
    }  # fmt: skip


def get_map(client, **params) -> AppMap:
    client.app.state.clock = lambda: NOW
    r = client.get("/api/v1/apps/shop/map", params={"range": "1h", "env": "test", **params})
    assert r.status_code == 200, r.text
    return AppMap.model_validate(r.json())


def by_title(m: AppMap) -> dict:
    return {s.title: s for s in m.steps}


def traffic(n_requests, aged=True):
    """`n_requests` requests, each: GET /a (100 ms) -> db (20 ms) and -> AI call (60 ms, $0.02).
    The first one is 40 minutes old when `aged`, so the app is not "still learning" by age."""
    events = []
    for t in range(1, n_requests + 1):
        base, at = t * 10, (NOW - 2400 if t == 1 and aged else NOW - 300)
        events += [
            http(base, trace=t, dur=100.0, at=at),
            sp(base + 1, "db", "db", base, t, at=at, dur=20.0),
        ]
        events += [
            llm_span(base + 2, base, t, at=at, dur=60.0),
            llm_event(base + 2, 0.02, t, at=at),
        ]
    return events


# -- states ---------------------------------------------------------------------------------------


def test_an_app_with_no_steps_is_empty(client):
    m = get_map(client)
    assert (m.state, m.steps, m.edges, m.requests) == ("empty", [], [], 0)


def test_under_20_requests_is_still_learning_and_makes_no_claims(client):
    post(client, traffic(3))
    m = get_map(client)
    assert m.state == "learning" and m.requests == 3 and len(m.steps) == 3
    assert (m.highlights.slowest, m.highlights.costliest) == (None, None)


def test_enough_requests_gives_ok_and_the_highlights(client):
    post(client, traffic(25))
    m = get_map(client)
    steps = by_title(m)
    assert m.state == "ok" and m.requests == 25
    assert m.highlights.costliest == steps["score"].id  # the AI step holds all the cost
    assert m.highlights.slowest == max(m.steps, key=lambda s: s.time_share).id
    assert m.highlights.failing is None


def test_a_young_app_is_learning_even_with_many_requests(client):
    post(client, traffic(25, aged=False))
    client.app.state.clock = lambda: NOW
    assert get_map(client).state == "learning"  # the first event is only five minutes old
    client.app.state.clock = lambda: NOW + 1200  # twenty minutes later it is not
    later = client.get("/api/v1/apps/shop/map", params={"range": "1h", "env": "test"}).json()
    assert later["state"] == "ok"


# -- derived numbers ------------------------------------------------------------------------------


def test_own_time_excludes_what_the_step_waited_for(client):
    post(client, traffic(25))
    s = by_title(get_map(client))
    # per request: GET /a 100 ms total, 20 + 60 inside its children -> 20 ms of its own
    total = 20.0 + 20.0 + 60.0  # own: endpoint 20, db 20, AI 60
    assert s["GET /a"].time_share == pytest.approx(20 / total, abs=0.01)
    assert s["db"].time_share == pytest.approx(20 / total, abs=0.01)
    assert s["score"].time_share == pytest.approx(60 / total, abs=0.01)
    assert sum(x.time_share for x in s.values()) == pytest.approx(1.0, abs=0.01)


def test_cost_is_passed_up_to_the_caller_but_not_counted_twice(client):
    post(client, traffic(25))
    s = by_title(get_map(client))
    assert s["score"].cost_usd == pytest.approx(0.5) and s["score"].cost_below_usd == 0
    assert s["GET /a"].cost_usd == 0 and s["GET /a"].cost_below_usd == pytest.approx(0.5)
    assert s["db"].cost_below_usd == 0


def test_a_cost_shared_by_two_callers_is_split_by_calls(client):
    events = []
    for t in range(1, 11):  # /a calls the AI step 3 times for every 1 call from /b
        events += [http(t * 100, "/a", trace=t)] + [
            llm_span(t * 100 + i, t * 100, t) for i in (1, 2, 3)
        ]
        events += [llm_event(t * 100 + i, 0.01, t) for i in (1, 2, 3)]
    for t in range(11, 21):
        events += [
            http(t * 100, "/b", trace=t),
            llm_span(t * 100 + 1, t * 100, t),
            llm_event(t * 100 + 1, 0.01, t),
        ]
    post(client, events)
    s = by_title(get_map(client))
    assert s["score"].cost_usd == pytest.approx(0.4)
    assert s["GET /a"].cost_below_usd == pytest.approx(0.3)  # 30 of the 40 calls
    assert s["GET /b"].cost_below_usd == pytest.approx(0.1)


def test_entries_are_the_steps_nobody_called(client):
    post(client, traffic(25))
    entries = {s.title for s in get_map(client).steps if s.entry}
    assert entries == {"GET /a"}


def test_arrows_carry_calls_and_failures(client):
    events = traffic(25)
    events += [sp(9_000, "db", "db", parent=10, trace=1, status="error", dur=5.0)]
    post(client, events)
    m = get_map(client)
    ids = {s.title: s.id for s in m.steps}
    arrow = next(e for e in m.edges if (e.from_, e.to) == (ids["GET /a"], ids["db"]))
    assert (arrow.calls, arrow.failed) == (26, 1)


def test_a_loop_in_the_data_does_not_hang_the_cost_pass(client):
    post(
        client, [sp(1, "a", trace=1), sp(2, "b", parent=1, trace=1), sp(3, "a", parent=2, trace=1)]
    )
    post(
        client, [sp(4, "b", trace=2), sp(5, "a", parent=4, trace=2), sp(6, "b", parent=5, trace=2)]
    )
    m = get_map(client)  # a -> b and b -> a both exist; it must still answer
    assert {s.title for s in m.steps} == {"a", "b"} and len(m.edges) == 2


def test_labels_are_the_same_sentences_as_the_request_story(client):
    assert story.STEP_NAMES is STEP_NAMES
    post(client, traffic(3) + [sp(500, "retrieve", trace=77)])
    for s in get_map(client).steps:
        assert s.kind_label == MAP_KIND_LABELS[s.kind]
    assert MAP_KIND_LABELS["llm"] == "Asked the AI model"


# -- before, failures, limit ----------------------------------------------------------------------


def test_previous_period_numbers_are_there_once_the_app_is_old_enough(client):
    old = [sp(i, "work", trace=i, at=P + 100, dur=40.0) for i in range(1, 11)]  # the period before
    old[0] = sp(1, "work", trace=1, at=P + 100, dur=40.0, status="error")
    new = [sp(100 + i, "work", trace=100 + i, at=NOW - 300, dur=40.0) for i in range(1, 6)]
    post(client, old + new)
    (s,) = get_map(client).steps
    assert (s.calls, s.previous_calls) == (5, 10)
    assert s.previous_failed_ratio == pytest.approx(0.1) and s.failed_ratio == 0
    assert s.previous_typical_ms is not None


def test_no_previous_numbers_when_the_app_has_no_before_yet(client):
    post(client, traffic(3))
    s = get_map(client).steps[0]
    previous = (s.previous_calls, s.previous_failed_ratio, s.previous_typical_ms)
    assert previous + (s.previous_cost_usd,) == (None, None, None, None)


def test_the_failing_step_is_named_with_its_last_failure(client):
    events = traffic(25)
    for i in range(5):
        broken = sp(8_000 + i, "db", "db", parent=10 * (i + 1), trace=i + 1, status="error")
        broken["attrs"]["error.type"] = "Timeout"
        events.append(broken)
    post(client, events)
    m = get_map(client)
    failing = next(s for s in m.steps if s.id == m.highlights.failing)
    assert failing.title == "db" and failing.failed == 5 and failing.failed_ratio >= 0.05
    assert failing.last_failure is not None and failing.last_failure.error_type == "Timeout"
    assert failing.last_failure.trace_id is not None


def test_a_last_failure_older_than_the_span_retention_has_no_trace_link(client):
    post(client, [sp(1, "work", status="error", trace=1)])
    client.app.state.settings.retention_spans_days = 0.0001  # about 9 seconds: the request is gone
    m = get_map(client)
    assert m.steps[0].last_failure is not None and m.steps[0].last_failure.trace_id is None


def test_limit_cuts_the_least_important_but_never_the_failing_step(client):
    events = traffic(25)
    events += [sp(8_000 + i, "tiny", trace=i + 1, dur=1.0, status="error") for i in range(1, 4)]
    post(client, events)
    full = get_map(client)
    cut = get_map(client, limit=2)
    assert len(cut.steps) == 2
    assert cut.highlights.failing in {s.id for s in cut.steps}  # kept although it is the smallest
    assert cut.hidden.steps == len(full.steps) - 2
    ids = {s.id for s in cut.steps}
    assert all(e.from_ in ids and e.to in ids for e in cut.edges)
    assert cut.hidden.edges == len(full.edges) - len(cut.edges)


def test_ranking_is_by_own_time_then_cost_then_failures(client):
    post(client, traffic(25))
    shares = [s.time_share for s in get_map(client).steps]
    assert shares == sorted(shares, reverse=True)


def test_code_location_is_shown_only_when_the_sdk_sent_it(client):
    where = {"code.function": "app.pipeline.run", "code.file": "app/pipeline.py", "code.line": 9}
    post(client, [sp(1, "new", **where), sp(2, "old", trace=2)])
    s = by_title(get_map(client))
    assert (s["new"].code.function, s["new"].code.file, s["new"].code.line) == (
        "app.pipeline.run",
        "app/pipeline.py",
        9,
    )
    assert s["old"].code is None


def test_other_apps_and_environments_are_not_mixed_in(client):
    post(client, traffic(3))
    other = client.get("/api/v1/apps/nobody/map", params={"range": "1h"}).json()
    assert other["state"] == "empty"
    assert get_map(client, env="prod").state == "empty"


# -- the link from the request story (A6) ------------------------------------------------


def test_every_story_step_names_the_map_step_it_belongs_to(client):
    post(client, traffic(25))
    ids = {s.id for s in get_map(client).steps}
    story_ = client.get(f"/api/v1/requests/{2:032x}").json()
    linked = [s["step_id"] for s in story_["steps"]]
    assert len(linked) == 3 and all(linked)
    assert set(linked) <= ids  # a click from the story always finds its step on the map


def test_a_span_the_map_leaves_out_has_no_step_id(client):
    post(client, [sp(1, "case 1", trace=9, **{"eval.run_id": "r1"})])
    steps = client.get(f"/api/v1/requests/{9:032x}").json()["steps"]
    assert [s["step_id"] for s in steps] == [None]
