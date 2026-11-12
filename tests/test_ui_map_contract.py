"""App map A0 (docs/APP_MAP.md): the contract, the golden examples and the empty endpoint.

E-1: four optional keys inside span attrs are accepted, and their absence is accepted too.
U-1: every `maps` entry of every golden file validates against the model and agrees with itself.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from llmops_server.api_ui.models_map import AppMap
from llmops_server.schemas import EventRejected, parse_event
from tests.conftest import AUTH, make_events

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = [
    p for p in sorted((ROOT / "docs" / "ui-api-examples").glob("*.json")) if p.stem != "error"
]


def step_id(kind: str, key: str) -> str:
    """docs/APP_MAP.md 2.4: "st_" + the first 12 hex characters of sha1(kind + newline + key)."""
    return "st_" + hashlib.sha1(f"{kind}\n{key}".encode()).hexdigest()[:12]


def key_of(step) -> str:
    """The identity key of a step as shown: the AI step is identified by its function."""
    return step.code.function if step.kind == "llm" and step.code else step.title


# -- E-1: the four reserved span attrs ----------------------------------------------------


def span(**attrs) -> dict:
    base = next(e for e in make_events("shop") if e["type"] == "span")
    return base | {"attrs": {**base["attrs"], **attrs}}


CODE_ATTRS = {
    "code.function": "examples.demo_app.pipeline.answer",
    "code.file": "examples/demo_app/pipeline.py",
    "code.line": 12,
    "step.label": "Find matching documents",
}


def test_span_with_the_four_reserved_keys_is_accepted_and_keeps_them():
    event = parse_event(span(**CODE_ATTRS))
    assert {k: event.attrs[k] for k in CODE_ATTRS} == CODE_ATTRS


def test_span_without_them_is_still_accepted():
    assert parse_event(span()).attrs


def test_the_reserved_keys_count_toward_the_32_key_limit_like_any_other():
    many = {f"k{i}": 1 for i in range(32)}
    with pytest.raises(EventRejected):
        parse_event(span(**many, **CODE_ATTRS))


def test_ingest_accepts_and_stores_a_span_with_code_attrs(client):
    r = client.post("/v1/ingest", json=[span(**CODE_ATTRS)], headers=AUTH)
    assert r.status_code == 202 and r.json()["accepted"] == 1
    assert client.app.state.writer.flush()


# -- U-1: the golden examples -------------------------------------------------------------


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_golden_maps_entry_validates_and_agrees_with_itself(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data["maps"]) == set(data["summaries"])  # one map per app that has a summary
    for app, raw in data["maps"].items():
        m = AppMap.model_validate(raw)
        assert (m.app, m.range) == (app, data["summaries"][app]["range"])
        assert m.env == data["summaries"][app]["env"]
        assert m.requests == data["summaries"][app]["requests_total"]
        assert json.loads(m.model_dump_json(by_alias=True)) == raw  # nothing is dropped or renamed
        ids = [s.id for s in m.steps]
        assert len(ids) == len(set(ids))
        for s in m.steps:
            assert s.id == step_id(s.kind, key_of(s)), s.title  # the real step_key formula
            if s.code:
                assert not s.code.file.startswith("/") and ":" not in s.code.file  # never absolute
                assert "\\" not in s.code.file
            assert (
                s.failed_ratio == pytest.approx(s.failed / s.calls, abs=0.001) if s.calls else True
            )
        for e in m.edges:
            assert e.from_ != e.to and {e.from_, e.to} <= set(ids)
        for pick in (m.highlights.slowest, m.highlights.costliest, m.highlights.failing):
            assert pick is None or pick in ids
        if m.steps:
            assert sum(s.time_share for s in m.steps) == pytest.approx(1.0, abs=0.01)
        assert m.hidden.steps == 0 and m.explain_available is False


def test_only_steps_with_no_caller_are_entries():
    data = json.loads((ROOT / "docs" / "ui-api-examples" / "healthy.json").read_text("utf-8"))
    for raw in data["maps"].values():
        m = AppMap.model_validate(raw)
        called = {e.to for e in m.edges}
        for s in m.steps:
            assert s.entry == (s.id not in called and s.kind == "http_server")


def test_the_failing_step_in_the_degraded_example_is_named_and_has_a_last_failure():
    data = json.loads((ROOT / "docs" / "ui-api-examples" / "degraded.json").read_text("utf-8"))
    m = AppMap.model_validate(data["maps"]["job-hunter"])
    failing = next(s for s in m.steps if s.id == m.highlights.failing)
    assert failing.title == "POST /apply" and failing.last_failure is not None
    assert failing.failed_ratio > 0.1


# -- U-1: the endpoint (A0: always empty) ------------------------------------------------


def test_map_endpoint_answers_empty_with_the_final_shape(client):
    r = client.get("/api/v1/apps/shop/map")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "max-age=15"
    m = AppMap.model_validate(r.json())
    assert (m.app, m.state, m.range, m.steps, m.edges, m.requests) == (
        "shop",
        "empty",
        "24h",
        [],
        [],
        0,
    )
    assert m.highlights.model_dump() == {"slowest": None, "costliest": None, "failing": None}


def test_map_endpoint_takes_env_range_and_limit_and_rejects_bad_ones(client):
    ok = client.get("/api/v1/apps/shop/map", params={"env": "prod", "range": "7d", "limit": 150})
    assert ok.status_code == 200 and ok.json()["env"] == "prod" and ok.json()["range"] == "7d"
    for params in ({"range": "30d"}, {"limit": 0}, {"limit": 151}):
        r = client.get("/api/v1/apps/shop/map", params=params)
        assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"


def test_edges_are_serialised_with_the_key_from_not_from_():
    raw = {"from": "st_407b8864ea7f", "to": "st_37bdcc855e2d", "calls": 1, "failed": 0}
    from llmops_server.api_ui.models_map import MapEdge

    assert MapEdge.model_validate(raw).model_dump(by_alias=True) == raw


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_story_step_id_in_the_examples_is_a_step_on_that_apps_map(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    for trace_id, story in data["stories"].items():
        on_map = {s["id"] for s in data["maps"][story["app"]]["steps"]}
        linked = [s["step_id"] for s in story["steps"] if s.get("step_id")]
        assert linked, trace_id  # the demo can show the link on every story
        assert set(linked) <= on_map, (trace_id, set(linked) - on_map)


def test_the_degraded_maps_last_failure_opens_a_story_that_exists_and_failed():
    data = json.loads((ROOT / "docs" / "ui-api-examples" / "degraded.json").read_text("utf-8"))
    m = AppMap.model_validate(data["maps"]["job-hunter"])
    traces = {s.last_failure.trace_id for s in m.steps if s.last_failure}
    assert traces and all(t in data["stories"] for t in traces)
    assert all(data["stories"][t]["outcome"] == "failed" for t in traces)
