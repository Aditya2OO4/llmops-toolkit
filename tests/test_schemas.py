import pytest

from llmops_server.schemas import EventRejected, parse_event
from tests.conftest import make_events


def _by_type(t: str) -> dict:
    return next(e for e in make_events("svc") if e["type"] == t)


@pytest.mark.parametrize("etype", ["span", "llm", "log", "task", "queue", "eval"])
def test_valid_event_per_type(etype):
    assert parse_event(_by_type(etype)).type == etype


def test_unknown_fields_ignored():
    ev = _by_type("queue")
    ev["whatever"] = 1
    assert parse_event(ev).queue == "default"


def test_unknown_type_and_non_object():
    with pytest.raises(EventRejected) as e1:
        parse_event({"type": "nope", "service": "a", "env": "x"})
    assert e1.value.reason == "unknown_type"
    with pytest.raises(EventRejected) as e2:
        parse_event("string")
    assert e2.value.reason == "not_object"


@pytest.mark.parametrize(
    ("etype", "patch"),
    [
        ("span", {"trace_id": "XYZ"}),
        ("span", {"span_id": "short"}),
        ("span", {"duration_ms": -1}),
        ("span", {"kind": "weird"}),
        ("span", {"attrs": {"http.route": "/a", "http.method": "GET"}}),  # no http.status
        ("span", {"attrs": {"k": [1]}}),
        ("span", {"attrs": {f"k{i}": 1 for i in range(33)}}),
        ("span", {"service": "Bad Service"}),
        ("span", {"env": ""}),
        ("llm", {"input_tokens": -1}),
        ("llm", {"error": "boom"}),
        ("llm", {"cost_usd": float("nan")}),
        ("log", {"level": "TRACE"}),
        ("task", {"state": "weird"}),
        ("queue", {"depth": -3}),
        ("eval", {"value": 1.5}),
        ("eval", {"mode": "live"}),
        ("eval", {"passed": "yes"}),
    ],
)
def test_invalid_events_rejected(etype, patch):
    ev = {**_by_type(etype), **patch}
    with pytest.raises(EventRejected) as exc:
        parse_event(ev)
    assert exc.value.reason == "invalid_schema"


def test_http_server_requires_route_method_status():
    ev = _by_type("span")
    del ev["attrs"]["http.route"]
    with pytest.raises(EventRejected):
        parse_event(ev)
    ev["kind"] = "db"  # other kinds need no http attrs
    assert parse_event(ev).kind == "db"


def test_log_message_truncated_to_8kb():
    ev = {**_by_type("log"), "msg": "x" * 20_000}
    assert len(parse_event(ev).msg) == 8192
