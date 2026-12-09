"""Phase 12: online eval - sampled live LLM calls scored off the request path."""

from __future__ import annotations

import threading
import time

import pytest

import llmops_toolkit as lo
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime, online
from llmops_toolkit.config import Settings
from llmops_toolkit.eval.evaluators import registry
from llmops_toolkit.eval.evaluators.registry import Score
from tests.test_eval_judge import fake_llm  # noqa: F401 - fixture
from tests.test_llm import chunk, openai_response
from tests.test_sdk_core import FakeClient, start


@pytest.fixture
def online_sdk(monkeypatch):
    """SDK with online eval on; returns (client, configure(**settings))."""
    online._warned.clear()
    monkeypatch.setattr(online, "worker", online._Worker())  # fresh queue/thread per test
    client = FakeClient()

    def configure(**kw):
        settings = Settings(service="online-svc", env="test", url="http://x", api_key="k", **kw)
        monkeypatch.setattr(lo, "_settings", settings)
        start(client, **kw)

    return client, configure


def events(client, kind: str) -> list[dict]:
    online.worker.drain(5)
    _runtime.shutdown(2.0)
    found = [e for e in client.events if e["type"] == kind]
    for e in found:
        parse_event(e)
    return found


@lo.track_llm("fake", "fake-model", "v7")
def ask(messages):
    return openai_response()


def test_sample_zero_scores_nothing(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=0.0)
    calls = []
    monkeypatch.setitem(registry._REGISTRY, "relevance", lambda ctx: calls.append(ctx))
    ask([{"role": "user", "content": "hi"}])
    assert events(client, "eval") == [] and calls == []


def test_sampled_call_scored_online_in_its_trace(online_sdk, fake_llm):  # noqa: F811
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    with lo.span("request") as req:
        ask([{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi there"}])
    (ev,) = events(client, "eval")
    llm_events = [e for e in client.events if e["type"] == "llm"]
    user_call = next(e for e in llm_events if e["model"] == "fake-model")
    assert ev["mode"] == "online" and ev["evaluator"] == "relevance"
    assert ev["trace_id"] == req.trace_id and ev["case_id"] == user_call["span_id"]
    assert ev["prompt_version"] == "v7" and ev["run_id"].startswith("online-online-svc-v7-")
    assert ev["raw"] == 5  # fake judge: question words all in the reply "hi there"
    # the judge ran inside the same trace and its own call was not sampled (no recursion)
    judge = [e for e in llm_events if e["model"] == "fake-judge"]
    assert len(judge) == 1 and judge[0]["trace_id"] == req.trace_id
    spans = {e["name"]: e for e in client.events if e["type"] == "span"}
    assert spans["judge relevance"]["trace_id"] == req.trace_id
    assert fake_llm[0]["json"]["messages"][1]["content"].count("<question>hi there</question>") == 1


def test_scoring_is_off_the_request_path(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    started = threading.Event()

    def slow(ctx):
        started.set()
        time.sleep(0.5)
        return Score(1.0, True)

    monkeypatch.setitem(registry._REGISTRY, "relevance", slow)
    t0 = time.perf_counter()
    ask([{"role": "user", "content": "q"}])
    assert time.perf_counter() - t0 < 0.1  # the 0.5 s evaluator did not block the call
    assert started.wait(2)
    assert len(events(client, "eval")) == 1


def test_streams_are_scored_with_the_full_text(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    seen = []
    monkeypatch.setitem(
        registry._REGISTRY, "relevance", lambda ctx: seen.append((ctx.question, ctx.text))
    )

    @lo.track_llm("fake", "fake-model")
    def stream(prompt):
        yield from (chunk("hello "), chunk("world"), chunk(usage=(1, 2)))

    assert "".join(c["choices"][0]["delta"]["content"] for c in stream("greet") if c["choices"])
    events(client, "eval")
    assert seen == [("greet", "hello world")]


def test_errors_unknown_evaluators_and_failures_are_skipped(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0, online_eval_evaluators="nope, relevance, valid_json")

    def boom(ctx):
        raise RuntimeError("judge down")

    monkeypatch.setitem(registry._REGISTRY, "relevance", boom)

    @lo.track_llm("fake", "fake-model")
    def failing(prompt):
        raise TimeoutError("t")

    with pytest.raises(TimeoutError):
        failing("x")
    ask([{"role": "user", "content": "q"}])
    evals = events(client, "eval")
    assert [e["evaluator"] for e in evals] == ["valid_json"]  # nope unknown, relevance failed
    assert any("unknown" in k for k in online._warned) and any("err:" in k for k in online._warned)


def test_full_queue_drops_without_blocking(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0, online_eval_queue_max=1)
    gate = threading.Event()
    monkeypatch.setitem(registry._REGISTRY, "relevance", lambda ctx: gate.wait(5) and None)
    t0 = time.perf_counter()
    for _ in range(5):
        ask([{"role": "user", "content": "q"}])
    assert time.perf_counter() - t0 < 0.5
    assert online.worker.dropped >= 3
    gate.set()


def test_partial_sampling_rate(monkeypatch):
    monkeypatch.setattr(lo, "_settings", Settings(online_eval_sample=0.3))
    hits = sum(online.should_sample() for _ in range(2000))
    assert 450 < hits < 750
    monkeypatch.setattr(lo, "_settings", Settings(online_eval_sample=0.0))
    assert not online.should_sample()


def test_run_id_fits_contract():
    assert len(online.run_id("s" * 64, "v" * 64)) <= 64
    assert online.run_id("svc", None).startswith("online-svc-none-")


def test_worker_waits_for_in_flight_requests(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    scored = threading.Event()
    monkeypatch.setitem(
        registry._REGISTRY, "relevance", lambda ctx: scored.set() or Score(1.0, True)
    )
    monkeypatch.setattr(online, "in_flight", online._InFlight())
    online.in_flight.enter()  # a request is being served
    ask([{"role": "user", "content": "q"}])
    assert not scored.wait(0.2)  # deferred while the request runs
    online.in_flight.exit()
    assert scored.wait(1)


def test_worker_defers_at_most_max_defer(online_sdk, monkeypatch):
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    monkeypatch.setattr(online, "MAX_DEFER_S", 0.3)
    scored = threading.Event()
    monkeypatch.setitem(
        registry._REGISTRY, "relevance", lambda ctx: scored.set() or Score(1.0, True)
    )
    monkeypatch.setattr(online, "in_flight", online._InFlight())
    online.in_flight.enter()  # never finishes: constant load
    ask([{"role": "user", "content": "q"}])
    assert scored.wait(2)  # scored anyway after the max wait


def test_question_found_in_a_whole_request_body(online_sdk, monkeypatch):
    """A raw httpx client passes the OpenAI-style body (json=payload) whole, as a method arg."""
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    seen = []
    monkeypatch.setitem(registry._REGISTRY, "relevance", lambda ctx: seen.append(ctx.question))

    class Client:
        @lo.track_llm("groq", "fake-model")
        def complete(self, payload):
            return openai_response()

    msgs = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "q?"}]
    body = {"model": "fake-model", "messages": msgs}
    Client().complete(body)
    events(client, "eval")
    assert seen == ["q?"]


def test_no_question_warns_once(online_sdk, monkeypatch, caplog):
    from llmops_toolkit.instrumentation import llm

    llm._warned.discard("no-question")
    client, configure = online_sdk
    configure(online_eval_sample=1.0)
    monkeypatch.setitem(registry._REGISTRY, "relevance", lambda ctx: None)

    @lo.track_llm("fake", "fake-model")
    def opaque(n: int):
        return openai_response()

    opaque(1)
    opaque(2)
    events(client, "eval")
    assert sum("no user message" in r.getMessage() for r in caplog.records) == 1
