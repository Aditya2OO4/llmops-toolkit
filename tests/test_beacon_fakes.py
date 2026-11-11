"""review-1 F-016: beacon reports cannot invent apps, carry free text, or fill the doctor's list."""

from __future__ import annotations

import time

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server import beacon
from llmops_server.config import ServerSettings
from llmops_server.main import create_app

KEY, API = "beacon-key-for-tests-0123", "api-key-for-tests-0123456"
AUTH = {"Authorization": f"Bearer {API}"}


def make(tmp_path) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'f.db'}",
        loki_url="",
        api_key=API,
        beacon_key=KEY,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    return TestClient(app, client=("127.0.0.1", 50000))


def tap(service="shop", page="/cart") -> dict:
    return {"type": "interaction", "service": service, "env": "prod", "ts": time.time(),
            "page": page, "input_mode": "mouse"}  # fmt: skip


def span(service="shop") -> dict:
    now = time.time()
    return {"type": "span", "service": service, "env": "prod", "trace_id": "a" * 32,
            "span_id": "b" * 16, "name": "GET /", "kind": "http_server", "start_ts": now - 0.1,
            "duration_ms": 100, "status": "ok",
            "attrs": {"http.route": "/", "http.method": "GET", "http.status": 200}}  # fmt: skip


def beacon_post(c: TestClient, events: list[dict]) -> dict:
    r = c.post(f"/v1/ingest?key={KEY}", json=events)
    assert r.status_code == 202, r.text
    return r.json()


def test_beacon_only_for_apps_that_sent_authenticated_events(tmp_path):
    with make(tmp_path) as c:
        assert beacon_post(c, [tap()])["accepted"] == 0
        assert c.post("/v1/ingest", json=[span()], headers=AUTH).json()["accepted"] == 1
        assert beacon_post(c, [tap(), tap(service="made-up")])["accepted"] == 1


def test_known_apps_survive_a_restart(tmp_path):
    with make(tmp_path) as c:
        assert c.post("/v1/ingest", json=[span()], headers=AUTH).json()["accepted"] == 1
        assert c.app.state.writer.flush()
    with make(tmp_path) as c:  # same database, fresh process state
        assert beacon_post(c, [tap()])["accepted"] == 1


@pytest.mark.parametrize(
    "page",
    ["https://evil.example/reset - sign in again", "//evil.example/x", "/a b", "cart", "/a\nb"],
)
def test_page_must_be_a_plain_path(tmp_path, page):
    with make(tmp_path) as c:
        c.post("/v1/ingest", json=[span()], headers=AUTH)
        assert beacon_post(c, [tap(page=page)])["accepted"] == 0


def test_real_guard_js_paths_are_accepted():
    for page in ["/", "/cart", "/item/:id", "/a-b_c.d~e/:id/x"]:
        assert beacon.page_ok(page), page


def test_beacon_events_do_not_create_doctor_entries(tmp_path):
    with make(tmp_path) as c:
        c.post("/v1/ingest", json=[span()], headers=AUTH)
        beacon_post(c, [tap()])
        rows = c.get("/v1/services", headers=AUTH).json()["services"]
    assert [(r["service"], sorted(r["events"])) for r in rows] == [("shop", ["span"])]
