"""Known gaps closed: a byte budget for the SDK buffer, and redaction of captured content."""

from __future__ import annotations

import pytest

import llmops_toolkit as lo
from llmops_toolkit import _runtime, redact
from llmops_toolkit.buffer import EventBuffer, estimate_size
from llmops_toolkit.config import Settings
from llmops_toolkit.instrumentation import llm as lo_llm
from tests.test_llm import collect, openai_response
from tests.test_sdk_core import FakeClient, start


def event(n: int, text_len: int = 600) -> dict:
    return {"type": "log", "msg": "x" * text_len, "n": n, "fields": {"k": "v"}}


# ---- byte budget ---------------------------------------------------------------------------
def test_buffer_drops_oldest_when_the_byte_budget_is_full():
    buf = EventBuffer(capacity=1000, max_bytes=2000)
    for n in range(5):  # each event is ~870 bytes: only two fit
        buf.put(event(n))
    kept = buf.drain(10)
    assert [e["n"] for e in kept] == [3, 4]  # the newest survive
    assert buf.dropped == 3
    assert buf.size_bytes == 0  # drain releases the budget


def test_one_event_bigger_than_the_whole_budget_is_dropped_not_stored():
    buf = EventBuffer(capacity=10, max_bytes=500)
    buf.put(event(1, text_len=5000))
    assert len(buf) == 0 and buf.dropped == 1 and buf.size_bytes == 0


def test_byte_budget_zero_keeps_the_count_limit_only():
    buf = EventBuffer(capacity=3, max_bytes=0)
    for n in range(5):
        buf.put(event(n, text_len=100_000))
    assert [e["n"] for e in buf.drain(10)] == [2, 3, 4] and buf.dropped == 2


def test_estimate_size_never_raises():
    assert estimate_size({"attrs": {1: object()}, "x": None}) > 0
    assert estimate_size(None) == 1024  # type: ignore[arg-type]


def test_runtime_uses_the_configured_byte_budget():
    client = FakeClient()
    start(client, queue_max_bytes=4096)
    assert _runtime.get().buffer.max_bytes == 4096
    assert Settings().queue_max_bytes == 32 * 1024 * 1024  # on by default


# ---- built-in redaction --------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "mail jane.doe+x@example.co.uk now",
        "Authorization: Bearer abcDEF123456789.token",
        "key sk-proj-abcdefghijklmnop1234",
        "token ghp_" + "a1" * 18,
        "aws AKIAABCDEFGHIJKLMNOP",
        "jwt eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0NTY.SflKxwRJSMeKKF2QT4fw",
        "card 4242 4242 4242 4242 expires",
        "card 4242-4242-4242-4242 expires",
    ],
)
def test_builtin_patterns_mask_secrets(text):
    out = redact.apply_builtin(text)
    assert redact.MASK in out and out != text
    for secret in ("jane.doe", "abcDEF123456789", "abcdefghijklmnop1234", "4242", "AKIAABCD"):
        assert secret not in out


@pytest.mark.parametrize(
    "text",
    ["order 12345 shipped", "call 1234 5678 9012 3456", "phone 555-0100", "plain words only"],
)
def test_builtin_patterns_leave_ordinary_text_alone(text):
    assert redact.apply_builtin(text) == text  # 1234 5678 9012 3456 fails the Luhn check


# ---- captured content is redacted ----------------------------------------------------------
def capture(monkeypatch, **kw) -> FakeClient:
    client = FakeClient()
    monkeypatch.setattr(lo, "_settings", Settings(capture_content=True, **kw))
    start(client, capture_content=True, **kw)
    return client


def test_captured_prompt_and_response_are_redacted(monkeypatch):
    client = capture(monkeypatch)

    @lo.track_llm("fake", "fake-model")
    def ask(messages):
        r = openai_response()
        r["choices"][0]["message"]["content"] = "write to bob@corp.io, key sk-abcdefghij123456789"
        return r

    ask([{"role": "user", "content": "my card is 4242 4242 4242 4242, mail ann@example.com"}])
    _, spans = collect(client)
    prompt, reply = spans[0]["attrs"]["llm.prompt"], spans[0]["attrs"]["llm.response"]
    assert "4242" not in prompt and "ann@example.com" not in prompt and redact.MASK in prompt
    assert "bob@corp.io" not in reply and "sk-abcdef" not in reply and redact.MASK in reply


def test_user_patterns_now_apply_to_captured_content_even_with_builtin_off(monkeypatch):
    client = capture(monkeypatch, redact_builtin=False, redact_patterns=[r"ORD-\d+"])

    @lo.track_llm("fake", "fake-model")
    def ask(messages):
        return openai_response()

    ask([{"role": "user", "content": "order ORD-998877 for ann@example.com"}])
    _, spans = collect(client)
    prompt = spans[0]["attrs"]["llm.prompt"]
    assert "ORD-998877" not in prompt  # the user's pattern
    assert "ann@example.com" in prompt  # built-in is off


def test_a_secret_cut_by_the_1kb_limit_is_never_sent(monkeypatch):
    client = capture(monkeypatch)

    @lo.track_llm("fake", "fake-model")
    def ask(messages):
        return openai_response()

    ask([{"role": "user", "content": "a" * 1000 + " ann@example.com"}])  # address straddles 1 KB
    _, spans = collect(client)
    assert "@" not in spans[0]["attrs"]["llm.prompt"]


def test_the_online_judge_receives_redacted_text(monkeypatch):
    client = capture(monkeypatch)
    seen: list = []
    monkeypatch.setattr(lo_llm.online, "should_sample", lambda: True)
    monkeypatch.setattr(lo_llm.online, "submit", seen.append)

    @lo.track_llm("fake", "fake-model")
    def ask(messages):
        r = openai_response()
        r["choices"][0]["message"]["content"] = "reach me at bob@corp.io"
        return r

    ask([{"role": "user", "content": "I am ann@example.com"}])
    collect(client)
    (job,) = seen
    assert "ann@example.com" not in job.question and "bob@corp.io" not in job.response
    assert redact.MASK in job.question and redact.MASK in job.response
