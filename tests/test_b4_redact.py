"""review-1 F-015: redaction patterns, a logger ignore list, and token-like URL parts masked."""

from __future__ import annotations

import logging

import pytest

from llmops_toolkit import _runtime, redact
from llmops_toolkit.config import Settings
from tests.test_instrumentation import FakeClient, flush, sdk  # noqa: F401 - sdk is a fixture
from tests.test_sdk_core import start


def log_events(client) -> list[dict]:
    return [e for e in flush(client) if e["type"] == "log"]


def test_patterns_mask_log_messages_and_fields():
    client = FakeClient()
    start(client, log_level="INFO", redact_patterns=[r"sk-[A-Za-z0-9]{8,}", r"\S+@\S+\.com"])
    from llmops_toolkit.instrumentation import logs

    logs.install(_runtime.get().settings)
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.INFO)
    try:
        logging.getLogger("shop.checkout").info(
            "calling with key=sk-abcdef123456 for jane@example.com",
            extra={"token": "sk-zzzzzzzz99"},
        )
        (event,) = [e for e in log_events(client) if e["logger"] == "shop.checkout"]
    finally:
        root.setLevel(old)
        for h in [h for h in root.handlers if isinstance(h, logs.LlmopsHandler)]:
            root.removeHandler(h)
    assert event["msg"] == "calling with key=[redacted] for [redacted]"
    assert event["fields"]["token"] == "[redacted]"


def test_span_attributes_are_redacted_too():
    client = FakeClient()
    start(client, redact_patterns=[r"secret-\d+"])
    from llmops_toolkit.spans import span

    with span("work", attrs={"note": "id secret-123 here", "n": 5}):
        pass
    (sp,) = [e for e in flush(client) if e["type"] == "span"]
    attrs = {k: v for k, v in sp["attrs"].items() if not k.startswith("code.")}
    assert attrs == {"note": "id [redacted] here", "n": 5}


def test_ignored_loggers_are_not_forwarded():
    client = FakeClient()
    start(client, log_ignore_loggers="audit, payments.raw")
    from llmops_toolkit.instrumentation import logs

    logs.install(_runtime.get().settings)
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.INFO)
    try:
        logging.getLogger("audit.login").info("jane signed in")
        logging.getLogger("payments.raw.card").info("pan 4111")
        logging.getLogger("payments.api").info("charged")
        names = [e["logger"] for e in log_events(client)]
    finally:
        root.setLevel(old)
        for h in [h for h in root.handlers if isinstance(h, logs.LlmopsHandler)]:
            root.removeHandler(h)
    assert names == ["payments.api"]


def test_an_invalid_pattern_is_skipped_not_fatal(caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        compiled = redact.compile_patterns(["(unclosed", r"ok-\d+"])
    assert len(compiled) == 1 and "invalid redact pattern" in caplog.text
    assert redact.apply(compiled, "x ok-12 y") == "x [redacted] y"


def test_patterns_come_from_a_json_env_var(monkeypatch):
    monkeypatch.setenv("LLMOPS_REDACT_PATTERNS", '["a+", "b{2}"]')
    assert Settings().redact_patterns == ["a+", "b{2}"]


@pytest.mark.parametrize(
    ("path", "masked"),
    [
        ("/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/sendMessage", "/[redacted]/sendMessage"),
        ("/v1/users/550e8400-e29b-41d4-a716-446655440000/orders", "/v1/users/[redacted]/orders"),
        ("/v1/chat/completions", "/v1/chat/completions"),
        ("/this-is-a-long-readable-article-name", "/this-is-a-long-readable-article-name"),
        ("/", "/"),
    ],
)
def test_token_like_path_segments_are_masked(path, masked):
    assert redact.mask_path(path) == masked
