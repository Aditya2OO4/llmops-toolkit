"""review-1 F-010: the beacon key is its own random setting, never derived from the API key."""

from __future__ import annotations

import hashlib
import hmac

import httpx
from fastapi.testclient import TestClient

from llmops_cli import stack
from llmops_server import beacon
from llmops_server.config import ServerSettings
from llmops_server.main import create_app

TAP = (
    '[{"type":"interaction","service":"shop","env":"test","ts":1,"page":"/a","input_mode":"touch"}]'
)
OLD_DERIVED = hmac.new(b"weak-api-key", b"llmops-beacon-v1", hashlib.sha256).hexdigest()[:24]


def make(tmp_path, **kw) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'b.db'}",
        loki_url="",
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        **kw,
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    return TestClient(app, client=("127.0.0.1", 50000))


def post(c: TestClient, key: str) -> int:
    headers = {"content-type": "text/plain"}
    return c.post(f"/v1/ingest?key={key}", content=TAP, headers=headers).status_code


def test_a_key_derived_from_the_api_key_is_refused(tmp_path):
    with make(tmp_path, api_key="weak-api-key") as c:
        assert post(c, OLD_DERIVED) == 401
        assert c.get("/api/v1/setup/status").json()["beacon_key"] is None


def test_the_configured_beacon_key_works_and_is_what_setup_shows(tmp_path):
    k = "b" * 24
    with make(tmp_path, api_key="weak-api-key", beacon_key=k) as c:
        assert post(c, k) == 202 and post(c, OLD_DERIVED) == 401
        assert c.get("/api/v1/setup/status").json()["beacon_key"] == k


def test_short_or_reused_beacon_keys_are_disabled():
    api = "a-strong-api-key-0123456789"
    assert beacon.public_key(ServerSettings(api_key=api, beacon_key="short")) == ""
    assert beacon.public_key(ServerSettings(api_key=api, beacon_key=api)) == ""
    assert beacon.public_key(ServerSettings(api_key="", beacon_key="b" * 24)) == ""
    assert beacon.public_key(ServerSettings(api_key=api, beacon_key="b" * 24)) == "b" * 24


def test_env_file_gets_a_beacon_key_and_keeps_existing_lines(tmp_path, monkeypatch):
    monkeypatch.delenv("LLMOPS_BEACON_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("LLMOPS_API_KEY=keep-me-0123456789\nLLMOPS_ENV=local\n", encoding="utf-8")
    added = stack.ensure_env_file(env)
    text = env.read_text(encoding="utf-8")
    assert "LLMOPS_BEACON_KEY" in added and "LLMOPS_API_KEY" not in added
    assert "LLMOPS_API_KEY=keep-me-0123456789\nLLMOPS_ENV=local\n" in text
    new = next(ln.split("=", 1)[1] for ln in text.splitlines() if ln.startswith("LLMOPS_BEACON"))
    assert len(new) >= 20 and stack.ensure_env_file(env) == []
