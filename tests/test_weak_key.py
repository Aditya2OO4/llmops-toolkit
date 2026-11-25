"""A guessable API key is called out at start-up (security audit 2026-11-25)."""

from __future__ import annotations

import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server.auth import weak_key
from llmops_server.config import ServerSettings
from llmops_server.main import create_app


@pytest.mark.parametrize("key", ["dev-key", "dev-key-change-me", "change-me-please-1234", "ci-key"])
def test_guessable_keys_are_weak(key):
    assert weak_key(key)


def test_random_key_is_not_weak():
    assert not weak_key("q3Vx9mT2pLw7Zk1dR8aN5cYh")


def _start(tmp_path, key: str) -> None:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'k.db'}",
        api_key=key,
        retention_interval_s=0,
        ui_dir=str(tmp_path),
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    with TestClient(app, client=("127.0.0.1", 50000)):
        pass


def test_server_warns_about_a_weak_key(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        _start(tmp_path, "dev-key-change-me")
    assert "short or looks like a placeholder" in caplog.text
    # scripts/ci_prod_check.py fails on any log line that mentions the ingest path
    assert "/v1/ingest" not in caplog.text


def test_server_is_quiet_about_a_strong_key(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        _start(tmp_path, "q3Vx9mT2pLw7Zk1dR8aN5cYh")
    assert "placeholder" not in caplog.text
