"""Phase 15 additions approved 2026-10-22 (found connecting a real app on Windows)."""

from __future__ import annotations

import logging

from typer.testing import CliRunner

import llmops_toolkit as lo
from llmops_cli import doctor
from llmops_cli.main import app as cli_app
from llmops_toolkit.config import Settings


def test_doctor_without_key_says_so_and_skips_the_key_check(monkeypatch, tmp_path):
    """Before: an empty `Bearer ` header made httpx raise LocalProtocolError, shown as the cause."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLMOPS_URL", "http://llmops.test")
    monkeypatch.setenv("LLMOPS_API_KEY", "")
    calls: list[str] = []

    class Ok:
        status_code = 200

        def raise_for_status(self):
            return None

    def get(url, headers=None, **kw):
        calls.append(url)
        if headers and headers.get("Authorization", "").strip() == "Bearer":
            raise doctor.httpx.LocalProtocolError("Illegal header value b'Bearer '")
        return Ok()

    monkeypatch.setattr(doctor.httpx, "get", get)
    result = CliRunner().invoke(cli_app, ["doctor"])
    assert result.exit_code == 1
    assert "LocalProtocolError" not in result.stdout
    assert "LLMOPS_API_KEY not set" in result.stdout
    assert calls == ["http://llmops.test/healthz"]  # no request with an empty key


def test_sdk_default_url_is_ipv4_loopback(monkeypatch):
    """`localhost` resolves to ::1 first on Windows while the server listens on IPv4."""
    monkeypatch.delenv("LLMOPS_URL", raising=False)
    assert Settings().url == "http://127.0.0.1:8765"


def test_init_warns_once_when_api_key_is_empty(monkeypatch, caplog):
    monkeypatch.delenv("LLMOPS_API_KEY", raising=False)
    monkeypatch.setattr(lo, "_key_warned", False)
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        lo.init(service="unit", url="http://127.0.0.1:9", api_key="")
        lo.init(service="unit", url="http://127.0.0.1:9", api_key="")
    hits = [r for r in caplog.records if "LLMOPS_API_KEY" in r.getMessage()]
    assert len(hits) == 1


def test_init_does_not_warn_when_sending_is_off_or_key_is_set(monkeypatch, caplog):
    monkeypatch.setattr(lo, "_key_warned", False)
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        lo.init(service="unit", url="", api_key="")
        lo.init(service="unit", url="http://127.0.0.1:9", api_key="k")
    assert not [r for r in caplog.records if "LLMOPS_API_KEY" in r.getMessage()]
