from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

import llmops_toolkit as lo
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime, context, pricing
from llmops_toolkit.config import Settings
from llmops_toolkit.instrumentation import llm as lo_llm
from llmops_toolkit.instrumentation.llm_usage import classify_error, extract_text, extract_usage
from tests.test_sdk_core import FakeClient, start


@pytest.fixture
def sdk(monkeypatch):
    pricing.reset()
    lo_llm._warned.clear()
    client = FakeClient()
    start(client)
    return client


def collect(client) -> tuple[list[dict], list[dict]]:
    _runtime.shutdown(2.0)
    for e in client.events:
        parse_event(e)  # everything must satisfy the server contract
    llm = [e for e in client.events if e["type"] == "llm"]
    spans = [e for e in client.events if e["type"] == "span" and e["kind"] == "llm"]
    return llm, spans


def openai_response(tokens_in=10, tokens_out=5) -> dict:
    return {
        "choices": [{"message": {"content": "hi there"}}],
        "usage": {"prompt_tokens": tokens_in, "completion_tokens": tokens_out},
    }


def chunk(text=None, usage=None) -> dict:
    c: dict = {"choices": [{"delta": {"content": text}}] if text is not None else []}
    if usage:
        c["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1]}
    return c


# ---- usage / error helpers ------------------------------------------------------------
def test_extract_usage_shapes():
    assert extract_usage(openai_response(3, 4)) == (3, 4)
    assert extract_usage({"usage": {"input_tokens": 7, "output_tokens": 8}}) == (7, 8)  # anthropic
    gemini = SimpleNamespace(
        usage_metadata=SimpleNamespace(prompt_token_count=2, candidates_token_count=9)
    )
    assert extract_usage(gemini) == (2, 9)
    assert extract_usage({"x_groq": {"usage": {"prompt_tokens": 1, "completion_tokens": 2}}}) == (
        1,
        2,
    )
    obj = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=5, completion_tokens=6))
    assert extract_usage(obj) == (5, 6)
    assert extract_usage({"usage": None}) is None and extract_usage("text") is None
    assert extract_usage({"usage": {"prompt_tokens": True}}) is None  # bool is not a count


def test_extract_text():
    assert extract_text(openai_response()) == "hi there"
    assert extract_text(chunk("tok")) == "tok" and extract_text(chunk()) is None


def test_classify_error():
    resp429 = SimpleNamespace(status_code=429)
    assert (
        classify_error(httpx.HTTPStatusError("x", request=None, response=resp429)) == "rate_limit"
    )
    rate_limit_error = type("RateLimitError", (Exception,), {})
    assert classify_error(rate_limit_error()) == "rate_limit"
    assert classify_error(httpx.ReadTimeout("t")) == "timeout"
    assert classify_error(TimeoutError()) == "timeout"
    assert classify_error(asyncio.TimeoutError()) == "timeout"
    assert classify_error(json.JSONDecodeError("m", "d", 0)) == "bad_json"
    assert classify_error(ValueError("x")) == "other"


# ---- pricing --------------------------------------------------------------------------
def test_pricing_exact_prefix_and_unknown(caplog):
    pricing.reset()
    assert pricing.cost_usd("fake", "fake-model", 1_000_000, 1_000_000) == pytest.approx(3.0)
    assert pricing.price_for("openai", "gpt-4o-mini-2024-07-18") == (0.15, 0.6)  # longer id
    assert pricing.price_for("groq", "llama-3.3-70b") == (0.59, 0.79)  # shorter id
    assert pricing.price_for("openai", "gpt-4o") == (2.5, 10.0)  # not gpt-4o-mini
    with caplog.at_level("WARNING", logger="llmops_toolkit"):
        assert pricing.cost_usd("x", "unknown-model", 100, 100) == 0.0
        pricing.cost_usd("x", "unknown-model", 100, 100)
    assert len([r for r in caplog.records if "no price" in r.message]) == 1


def test_pricing_file_override(tmp_path, monkeypatch):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"models": {"acme/big": {"input": 10, "output": 20}}}))
    monkeypatch.setattr(lo, "_settings", Settings(pricing_file=str(f)))
    pricing.reset()
    assert pricing.cost_usd("acme", "big", 1_000_000, 0) == pytest.approx(10.0)
    assert pricing.cost_usd("fake", "fake-model", 1_000_000, 0) == pytest.approx(
        1.0
    )  # built-in kept
    monkeypatch.setattr(lo, "_settings", Settings(pricing_file=str(tmp_path / "missing.json")))
    pricing.reset()
    assert pricing.cost_usd("fake", "fake-model", 1_000_000, 0) == pytest.approx(1.0)  # no raise


# ---- non-streaming ----------------------------------------------------------------------
def test_sync_call_records_tokens_cost_latency_and_child_span(sdk):
    @lo.track_llm(provider="fake", model="fake-model", prompt_version="v3")
    def ask(prompt):
        return openai_response(1000, 500)

    with lo.span("root") as root:
        assert ask("hello")["usage"]["prompt_tokens"] == 1000  # return value untouched
    (ev,), (sp,) = collect(sdk)
    assert (ev["input_tokens"], ev["output_tokens"]) == (1000, 500)
    assert ev["cost_usd"] == pytest.approx(1000 * 1e-6 + 500 * 2e-6)
    assert ev["provider"] == "fake" and ev["prompt_version"] == "v3"
    assert ev["streaming"] is False and ev["ttft_ms"] is None and ev["error"] is None
    assert ev["latency_ms"] >= 0 and ev["trace_id"] == root.trace_id
    assert sp["span_id"] == ev["span_id"] and sp["parent_id"] == root.span_id
    assert sp["attrs"]["llm.input_tokens"] == 1000 and sp["status"] == "ok"
    assert context.current() == (None, None)


def test_call_outside_a_trace_starts_one(sdk):
    @lo.track_llm("fake", "fake-model")
    def ask():
        return openai_response()

    ask()
    (ev,), (sp,) = collect(sdk)
    assert len(ev["trace_id"]) == 32 and sp["parent_id"] is None and ev["prompt_version"] is None


def test_inner_spans_nest_under_the_llm_span(sdk):
    @lo.track_llm("fake", "fake-model")
    def ask():
        with lo.span("provider-call"):
            pass
        return openai_response()

    ask()
    _runtime.shutdown(2.0)
    inner = next(e for e in sdk.events if e.get("name") == "provider-call")
    llm_span = next(e for e in sdk.events if e["type"] == "span" and e["kind"] == "llm")
    assert inner["parent_id"] == llm_span["span_id"]


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (
            httpx.HTTPStatusError("x", request=None, response=SimpleNamespace(status_code=429)),
            "rate_limit",
        ),
        (httpx.ReadTimeout("slow"), "timeout"),
        (json.JSONDecodeError("bad", "{", 0), "bad_json"),
        (RuntimeError("boom"), "other"),
    ],
)
def test_errors_are_classified_recorded_and_reraised(sdk, exc, expected):
    @lo.track_llm("fake", "fake-model")
    def ask():
        raise exc

    with pytest.raises(type(exc)):
        ask()
    (ev,), (sp,) = collect(sdk)
    assert ev["error"] == expected and ev["input_tokens"] == 0 and ev["cost_usd"] == 0
    assert sp["status"] == "error" and sp["attrs"]["error.type"] == expected


def test_missing_usage_warns_once_and_records_zero(sdk, caplog):
    @lo.track_llm("fake", "fake-model")
    def ask():
        return {"choices": []}

    with caplog.at_level("WARNING", logger="llmops_toolkit"):
        ask()
        ask()
    assert len([r for r in caplog.records if "no token usage" in r.message]) == 1
    llm, _ = collect(sdk)
    assert [e["input_tokens"] for e in llm] == [0, 0]


async def test_async_call(sdk):
    @lo.track_llm("fake", "fake-model", "v1")
    async def ask():
        await asyncio.sleep(0.05)
        return openai_response(4, 6)

    with lo.span("root"):
        await ask()
    (ev,), _ = collect(sdk)
    assert (ev["input_tokens"], ev["output_tokens"], ev["streaming"]) == (4, 6, False)
    # The Windows event loop clock ticks every ~15.6 ms, so the sleep can end up to one tick early.
    assert ev["latency_ms"] >= 30


async def test_async_error(sdk):
    @lo.track_llm("fake", "fake-model")
    async def ask():
        raise httpx.ReadTimeout("t")

    with pytest.raises(httpx.ReadTimeout):
        await ask()
    (ev,), _ = collect(sdk)
    assert ev["error"] == "timeout"


# ---- streaming ----------------------------------------------------------------------------
def test_sync_generator_stream_ttft_usage_and_cost(sdk):
    import time

    @lo.track_llm("fake", "fake-model", "v2")
    def stream():
        time.sleep(0.05)
        yield chunk()  # no content yet (role-only chunk)
        time.sleep(0.05)
        yield chunk("a")
        yield chunk("b")
        yield chunk(usage=(20, 2))

    with lo.span("root") as root:
        got = [c for c in stream()]
    assert len(got) == 4
    (ev,), (sp,) = collect(sdk)
    assert ev["streaming"] is True and (ev["input_tokens"], ev["output_tokens"]) == (20, 2)
    assert ev["ttft_ms"] >= 90  # to the first content chunk, not the role-only one
    assert ev["latency_ms"] >= ev["ttft_ms"] and ev["trace_id"] == root.trace_id
    assert sp["parent_id"] == root.span_id


def test_stream_object_with_context_manager_and_close(sdk):
    class FakeStream:
        def __init__(self):
            self.closed, self.entered = False, False
            self._it = iter([chunk("x"), chunk(usage=(1, 1))])
            self.response = "http-response"

        def __iter__(self):
            return self

        def __next__(self):
            return next(self._it)

        def __enter__(self):
            self.entered = True
            return self

        def __exit__(self, *a):
            self.closed = True

        def close(self):
            self.closed = True

    inner = FakeStream()

    @lo.track_llm("fake", "fake-model")
    def ask():
        return inner

    with ask() as s:
        assert s.response == "http-response"  # attribute delegation
        for _ in s:
            pass
    assert inner.entered and inner.closed
    (ev,), _ = collect(sdk)
    assert ev["streaming"] is True and ev["output_tokens"] == 1


def test_stream_error_midway_is_recorded_and_raised(sdk):
    @lo.track_llm("fake", "fake-model")
    def stream():
        yield chunk("a")
        raise httpx.ReadTimeout("cut")

    with pytest.raises(httpx.ReadTimeout):
        list(stream())
    (ev,), (sp,) = collect(sdk)
    assert ev["error"] == "timeout" and ev["ttft_ms"] is not None and sp["status"] == "error"


def test_abandoned_stream_is_closed_without_error(sdk):
    @lo.track_llm("fake", "fake-model")
    def stream():
        yield chunk("a")
        yield chunk("b")
        yield chunk(usage=(3, 3))

    s = stream()
    next(iter(s))
    s.close()
    del s
    (ev,), _ = collect(sdk)
    assert ev["error"] is None and ev["streaming"] is True


async def test_async_generator_stream(sdk):
    @lo.track_llm("fake", "fake-model")
    async def stream():
        yield chunk("a")
        await asyncio.sleep(0.01)
        yield chunk(usage=(5, 1))

    with lo.span("root"):
        got = [c async for c in stream()]
    assert len(got) == 2
    (ev,), _ = collect(sdk)
    assert ev["streaming"] is True and (ev["input_tokens"], ev["output_tokens"]) == (5, 1)


async def test_coroutine_returning_async_stream(sdk):
    async def agen():
        yield chunk("a")
        yield chunk(usage=(8, 2))

    @lo.track_llm("fake", "fake-model")
    async def create():
        return agen()

    stream = await create()
    async for _ in stream:
        pass
    (ev,), _ = collect(sdk)
    assert ev["streaming"] is True and ev["output_tokens"] == 2


# ---- safety --------------------------------------------------------------------------------
def test_content_is_not_captured_by_default_and_is_when_enabled(sdk, monkeypatch):
    @lo.track_llm("fake", "fake-model")
    def ask(messages):
        return openai_response()

    ask([{"role": "user", "content": "secret"}])
    llm, spans = collect(sdk)
    assert "llm.prompt" not in spans[0]["attrs"] and "secret" not in json.dumps(llm)

    client = FakeClient()
    monkeypatch.setattr(lo, "_settings", Settings(capture_content=True))
    start(client, capture_content=True)
    ask([{"role": "user", "content": "secret"}])
    _, spans = collect(client)
    assert (
        "secret" in spans[0]["attrs"]["llm.prompt"]
        and spans[0]["attrs"]["llm.response"] == "hi there"
    )
    assert len(spans[0]["attrs"]["llm.prompt"]) <= 1024  # contract limit for attr strings


def test_sdk_failure_never_breaks_the_wrapped_function(sdk, monkeypatch):
    monkeypatch.setattr(_runtime, "emit", lambda e: (_ for _ in ()).throw(RuntimeError("sdk bug")))

    @lo.track_llm("fake", "fake-model")
    def ask():
        return openai_response()

    assert ask()["usage"]["prompt_tokens"] == 10


def test_works_before_init():
    _runtime.shutdown()

    @lo.track_llm("fake", "fake-model")
    def ask():
        return openai_response()

    assert ask()["usage"]["completion_tokens"] == 5
