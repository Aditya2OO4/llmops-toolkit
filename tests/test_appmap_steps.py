"""App map A2: step identity (docs/APP_MAP.md 2.4), the pure part."""

from __future__ import annotations

import hashlib

import pytest

from llmops_server.appmap.steps import (
    MAX_STEPS_PER_APP,
    Step,
    StepCap,
    collapse_digits,
    is_publish,
    skipped,
    step_for_span,
    step_id,
)


def span(kind="internal", name="work", **attrs) -> dict:
    return {"kind": kind, "name": name, "attrs": attrs}


def test_step_id_is_the_documented_formula():
    expected = "st_" + hashlib.sha1(b"http_server\nGET /items/{id}").hexdigest()[:12]
    assert step_id("http_server", "GET /items/{id}") == expected
    assert step_id("db", "SELECT") != step_id("redis", "SELECT")  # the kind is part of the identity


def test_http_server_uses_method_and_route_template():
    s = step_for_span(
        span(
            "http_server", "GET /items/{id}", **{"http.method": "get", "http.route": "/items/{id}"}
        )
    )
    assert (s.key, s.title) == ("GET /items/{id}", "GET /items/{id}")


def test_http_server_from_an_old_sdk_falls_back_to_the_span_name():
    s = step_for_span(span("http_server", "POST /apply"))
    assert s.key == "POST /apply"
    raw = step_for_span(
        span("http_server", "GET /users/12345/orders", **{"http.route": "/users/12345/orders"})
    )
    assert raw.key == "GET unknown"  # a raw-looking path never becomes a new step


def test_task_uses_the_celery_name_else_the_span_name():
    assert (
        step_for_span(span("task", "task send_email", **{"celery.task": "app.send_email"})).key
        == "app.send_email"
    )
    assert step_for_span(span("task", "task send_email")).key == "send_email"


def test_publish_and_task_are_the_same_step_but_only_the_task_is_counted():
    publish = span("task", "publish send_email")
    task = span("task", "task send_email", **{"celery.task": "send_email"})
    assert step_for_span(publish).step_id == step_for_span(task).step_id
    assert is_publish(publish) and not is_publish(task)


def test_llm_step_is_the_function_when_known_else_the_model():
    new = step_for_span(
        span(
            "llm",
            "llm groq/llama",
            **{"code.function": "app.pipeline.score_resume", "llm.model": "llama"},
        )
    )
    assert (new.key, new.title, new.detail) == (
        "app.pipeline.score_resume",
        "score_resume",
        "llama",
    )
    old = step_for_span(
        span("llm", "llm groq/llama", **{"llm.provider": "groq", "llm.model": "llama"})
    )
    assert (old.key, old.title, old.detail) == ("groq/llama", "llama", "groq")
    assert step_for_span(span("llm", "llm")).key == "unknown/unknown"


def test_http_client_is_the_host_and_db_and_redis_the_name():
    assert step_for_span(span("http_client", "GET api.example.com")).key == "api.example.com"
    assert step_for_span(span("db", "SELECT")).key == "SELECT"
    assert step_for_span(span("redis", "GET cache")).key == "GET cache"


def test_internal_uses_the_label_when_there_is_one():
    plain = step_for_span(span("internal", "retrieve"))
    labelled = step_for_span(
        span("internal", "retrieve", **{"step.label": "Find matching documents"})
    )
    assert (plain.title, labelled.title) == ("retrieve", "Find matching documents")
    assert plain.step_id == labelled.step_id  # the label is a title, not an identity


def test_code_location_is_carried_and_checked():
    s = step_for_span(
        span("internal", "x", **{"code.function": "a.b", "code.file": "a/b.py", "code.line": 7})
    )
    assert (s.function, s.file, s.line) == ("a.b", "a/b.py", 7)
    bad = step_for_span(span("internal", "x", **{"code.line": 0, "code.file": 5}))
    assert (bad.file, bad.line) == (None, None)  # wrong types are ignored, not stored


def test_names_that_differ_only_by_digits_are_one_step():
    assert collapse_digits("user 123") == collapse_digits("user 456") == "user #"
    a = step_for_span(span("internal", "load user 123"))
    b = step_for_span(span("internal", "load user 98765"))
    assert a.step_id == b.step_id and a.title == "load user #"


def test_eval_spans_are_left_out():
    row = span("internal", "case 3", **{"eval.run_id": "r1"})
    assert skipped(row) and step_for_span(row) is None


def test_the_151st_step_becomes_other_and_known_steps_stay():
    cap = StepCap()
    kept = [
        cap("shop", "prod", Step("internal", f"s{i}", f"s{i}")) for i in range(MAX_STEPS_PER_APP)
    ]
    assert all(s.key != "other" for s in kept)
    extra = cap("shop", "prod", Step("internal", "one-too-many", "one-too-many"))
    assert (extra.kind, extra.key) == ("internal", "other")
    assert cap("shop", "prod", Step("internal", "s5", "s5")).key == "s5"  # already known
    assert (
        cap("shop", "other-env", Step("internal", "fresh", "fresh")).key == "fresh"
    )  # per app and env
    again = cap("shop", "prod", Step("internal", "another", "another"))
    assert again.step_id == extra.step_id  # one `other` per kind, not one per extra step


def test_the_cap_remembers_steps_stored_before_a_restart():
    stored = [step_id("internal", f"s{i}") for i in range(MAX_STEPS_PER_APP)]
    cap = StepCap(lambda service, env: stored)
    assert cap("shop", "prod", Step("internal", "brand-new", "brand-new")).key == "other"
    assert cap("shop", "prod", Step("internal", "s7", "s7")).key == "s7"


@pytest.mark.parametrize(
    "kind", ["http_server", "task", "llm", "http_client", "db", "redis", "internal"]
)
def test_every_kind_gives_a_step(kind):
    assert step_for_span(span(kind, "name x")) is not None
