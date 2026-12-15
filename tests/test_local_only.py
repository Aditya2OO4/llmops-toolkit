"""review-1 F-006 (D4): no login in the alpha, so the screens and the key stay on this machine."""

from __future__ import annotations

import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from llmops_cli import server_cmd
from llmops_cli.main import app as cli_app
from llmops_server import local_only, serve
from llmops_server.config import ServerSettings
from llmops_server.main import create_app

API = "api-key-for-tests-0123456"
AUTH = {"Authorization": f"Bearer {API}"}
REMOTE, LOCAL = ("203.0.113.7", 50000), ("127.0.0.1", 50000)


def make(tmp_path, peer, **kw) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'r.db'}",
        loki_url="",
        api_key=API,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        **kw,
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    return TestClient(app, client=peer)


PRIVATE = ["/", "/apps/demo", "/api/v1/setup/status", "/api/v1/apps", "/docs", "/openapi.json",
           "/metrics", "/ui/traces/abc"]  # fmt: skip


@pytest.mark.parametrize("path", PRIVATE)
def test_remote_callers_get_403_for_screens_and_read_api(tmp_path, path):
    with make(tmp_path, REMOTE) as c:
        r = c.get(path)
    assert r.status_code == 403 and "LLMOPS_ALLOW_REMOTE_UI" in r.text
    assert "llmops password" in r.text


def test_remote_writes_to_the_ui_api_are_refused(tmp_path):
    with make(tmp_path, REMOTE) as c:
        assert c.put("/api/v1/apps/demo/alerts", json={}).status_code == 403


def test_ingest_health_and_guard_js_stay_open_to_remote_apps(tmp_path):
    with make(tmp_path, REMOTE) as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/guard.js").status_code == 200
        assert c.post("/v1/ingest", json=[], headers=AUTH).status_code == 202
        assert c.get("/v1/services", headers=AUTH).status_code == 200


def test_setup_status_gives_the_full_key_to_loopback_only(tmp_path):
    with make(tmp_path, LOCAL) as c:
        assert c.get("/api/v1/setup/status").json()["api_key"] == API
    with make(tmp_path, REMOTE, allow_remote_ui=True) as c:  # e.g. Docker: screens on, key not
        body = c.get("/api/v1/setup/status").json()
    assert body["api_key"] is None and body["api_key_hint"] == "api-...56"


def test_allow_remote_ui_opens_the_screens_and_warns(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        with make(tmp_path, REMOTE, allow_remote_ui=True) as c:
            assert c.get("/api/v1/apps").status_code == 200
    assert any("LLMOPS_ALLOW_REMOTE_UI" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("peer", ["127.0.0.1", "127.8.9.1", "::1"])
def test_loopback_addresses(peer):
    assert local_only.is_loopback(peer)


@pytest.mark.parametrize("peer", ["203.0.113.7", "172.17.0.1", "testclient", "", None])
def test_not_loopback(peer):
    assert not local_only.is_loopback(peer)


def test_serve_refuses_a_non_loopback_bind_unless_allowed(capsys):
    for host in ("127.0.0.1", "::1", "localhost"):
        serve.check_bind(host, allow_remote=False)
    with pytest.raises(SystemExit) as stop:
        serve.check_bind("0.0.0.0", allow_remote=False)
    assert stop.value.code == 1 and "LLMOPS_ALLOW_REMOTE_UI" in capsys.readouterr().err
    serve.check_bind("0.0.0.0", allow_remote=True)  # allowed; the server warns when it starts


def test_llmops_server_refuses_0_0_0_0(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLMOPS_ALLOW_REMOTE_UI", raising=False)
    monkeypatch.setenv("LLMOPS_API_KEY", API)
    monkeypatch.setenv("LLMOPS_BEACON_KEY", "beacon-key-for-tests-0123")
    runs: list = []
    monkeypatch.setattr(server_cmd, "_run", lambda host, port: runs.append(host))
    result = CliRunner().invoke(cli_app, ["server", "--host", "0.0.0.0"])
    assert result.exit_code == 1 and runs == []
    assert "LLMOPS_ALLOW_REMOTE_UI" in result.output
