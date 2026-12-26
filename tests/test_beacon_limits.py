"""review-1 F-003: beacon limits a sender cannot step around, and stored times that stay sane."""

from __future__ import annotations

import time
from datetime import timezone
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from llmops_server import beacon, ingest
from llmops_server.config import ServerSettings
from llmops_server.main import create_app
from llmops_server.models_ui import interactions

KEY = "beacon-key-for-tests-0123"


def make(tmp_path, host="203.0.113.9", **kw) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'l.db'}",
        loki_url="",
        api_key="api-key-for-tests-0123456",
        beacon_key=KEY,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        **kw,
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    app.state.known_apps.add(["shop", "other"])  # these apps sent events with the API key (F-016)
    return TestClient(app, client=(host, 50000))


def tap(service="shop", ts=None, page="/a") -> dict:
    t = time.time() if ts is None else ts
    return {"type": "interaction", "service": service, "env": "test", "ts": t, "page": page,
            "input_mode": "touch"}  # fmt: skip


def post(c: TestClient, events: list[dict], ua="Mozilla/5.0", origin=None):
    headers = {"user-agent": ua} | ({"origin": origin} if origin else {})
    return c.post(f"/v1/ingest?key={KEY}", json=events, headers=headers)


def test_a_new_user_agent_per_request_does_not_get_a_new_budget(tmp_path, monkeypatch):
    # The limit resets when the clock minute changes: pin the clock so the 61 requests share one.
    now = time.time()
    monkeypatch.setattr(ingest, "time", SimpleNamespace(time=lambda: now))
    with make(tmp_path) as c:
        codes = [post(c, [tap()], ua=f"Mozilla/5.0 bot-{i}").status_code for i in range(61)]
    assert codes[:60] == [202] * 60 and codes[60] == 429


def test_global_budget_per_minute_across_ip_prefixes(tmp_path):
    with make(tmp_path, host="198.51.100.1", beacon_max_per_minute=3) as a:
        other = TestClient(a.app, client=("192.0.2.1", 50000))  # another /24, same server
        assert post(a, [tap(), tap()]).status_code == 202
        assert post(other, [tap()]).status_code == 202
        assert post(other, [tap()]).status_code == 429  # its own prefix budget is not the limit


def test_daily_budget_per_service(tmp_path):
    with make(tmp_path, beacon_max_per_day=2) as c:
        r = post(c, [tap(), tap(), tap(), tap(service="other")])
        assert r.status_code == 202 and r.json()["accepted"] == 3
        assert "budget" in r.json()["errors"][0]["reason"]


def test_beacon_times_are_clamped_to_now(tmp_path):
    with make(tmp_path) as c:
        assert post(c, [tap(ts=1), tap(ts=time.time() + 10 * 86400)]).status_code == 202
        assert c.app.state.writer.flush()
        with c.app.state.engine.connect() as conn:
            stamps = [
                row.ts.replace(tzinfo=timezone.utc).timestamp()
                for row in conn.execute(select(interactions))
            ]
    now = time.time()
    assert len(stamps) == 2 and all(abs(ts - now) <= beacon.MAX_SKEW_S + 5 for ts in stamps)


def test_allowed_origins_when_configured(tmp_path):
    with make(
        tmp_path, beacon_allowed_origins="https://shop.example, https://www.shop.example"
    ) as c:
        assert post(c, [tap()], origin="https://shop.example").status_code == 202
        assert post(c, [tap()], origin="https://evil.example").status_code == 403
        assert post(c, [tap()]).status_code == 403  # no Origin header at all
    with make(tmp_path) as c:  # not configured: any origin
        assert post(c, [tap()], origin="https://anything.example").status_code == 202


def test_limiter_forgets_the_old_minute_at_once():
    limiter = beacon.Limiter()
    for i in range(6000):
        assert limiter.allow(f"p{i}", 1, now=0)
    assert limiter.allow("p0", 1, now=60) and limiter.size == 1
