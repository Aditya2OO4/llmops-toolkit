"""review-1 F-013: one invalid setting must not discard the valid ones (API key, URL)."""

from __future__ import annotations

import logging

import pytest

import llmops_toolkit as lo
from llmops_toolkit.config import Settings, normalize_service


@pytest.fixture
def init_only(monkeypatch):
    """init() without starting the sender thread, logging hooks or auto-instrumentation."""
    monkeypatch.setattr(lo._runtime, "start", lambda s: None)
    monkeypatch.setattr(lo.logs, "install", lambda s: None)
    monkeypatch.setattr(lo.auto, "start", lambda s: None)
    for name in ("SERVICE", "ENV", "URL", "API_KEY", "LOG_LEVEL"):
        monkeypatch.delenv(f"LLMOPS_{name}", raising=False)
    monkeypatch.setattr(lo, "_settings", Settings.model_construct())


def test_capitals_and_spaces_in_service_are_normalised_not_rejected(init_only):
    s = lo.init(service="MyApp", url="http://srv:1", api_key="secret")
    assert (s.service, s.url, s.api_key) == ("myapp", "http://srv:1", "secret")
    assert lo.init(service="My Cool App").service == "my-cool-app"


def test_service_from_the_environment_is_normalised_too(init_only, monkeypatch):
    monkeypatch.setenv("LLMOPS_SERVICE", "Billing API")
    monkeypatch.setenv("LLMOPS_API_KEY", "k")
    s = lo.init()
    assert (s.service, s.api_key) == ("billing-api", "k")


def test_one_bad_field_keeps_every_other_field(init_only, caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        s = lo.init(service="ok", url="http://srv:1", api_key="secret", log_level="LOUD")
    assert s.log_level == "INFO"  # the default for that field only
    assert (s.service, s.url, s.api_key) == ("ok", "http://srv:1", "secret")
    assert any("log_level" in r.getMessage() for r in caplog.records)


def test_bad_env_var_falls_back_alone_and_keeps_the_key(init_only, monkeypatch):
    monkeypatch.setenv("LLMOPS_LOG_LEVEL", "LOUD")
    monkeypatch.setenv("LLMOPS_API_KEY", "from-env")
    s = lo.init(service="ok")
    assert (s.log_level, s.api_key) == ("INFO", "from-env")


def test_unusable_service_gets_the_default_name_and_keeps_the_key(init_only):
    s = lo.init(service="", api_key="secret")
    assert (s.service, s.api_key) == ("unknown-service", "secret")


def test_normalize_service_limits_length():
    assert normalize_service("A" * 100) == "a" * 64
