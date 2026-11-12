"""review-1 F-025: Host check against DNS rebinding, Origin check on writes, security headers."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server import web_guard
from llmops_server.config import ServerSettings
from llmops_server.main import create_app
from tests.conftest import API_KEY, AUTH

STATUS = "/api/v1/setup/status"
WRITE = "/api/v1/apps/shop/guard/ignored"


def make_client(tmp_path, **settings):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    cfg = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'g.db'}",
        api_key=API_KEY,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        ui_dir=str(ui),
        **settings,
    )
    app = create_app(cfg, loki_transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    return TestClient(app, client=("127.0.0.1", 50000))


@pytest.fixture
def web(tmp_path):
    with make_client(tmp_path) as c:
        yield c


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("127.0.0.1:8765", True),
        ("localhost:8765", True),
        ("[::1]:8765", True),
        ("192.168.1.20:8765", True),
        ("llmops-server:8765", True),
        ("testserver", True),
        ("app.localhost", True),
        ("evil.example.com", False),
        ("evil.example.com:8765", False),
        ("127.0.0.1.evil.example.com", False),
    ],
)
def test_host_check(host, ok):
    assert web_guard.host_ok(host, {"localhost"}) is ok


def test_rebinding_host_is_refused_on_screens_and_the_api(web):
    assert web.get(STATUS).status_code == 200
    bad = {"host": "evil.example.com:8765"}
    assert web.get(STATUS, headers=bad).status_code == 421
    assert web.get("/", headers=bad).status_code == 421
    assert web.get("/docs", headers=bad).status_code == 421


def test_ingest_health_script_and_metrics_do_not_check_the_host(web):
    bad = {"host": "evil.example.com"}
    assert web.get("/healthz", headers=bad).status_code == 200
    assert web.get("/guard.js", headers=bad).status_code == 200
    assert web.get("/metrics", headers=bad).status_code == 200
    assert web.get("/v1/services", headers=AUTH | bad).status_code == 200


def test_public_url_and_allowed_hosts_open_more_names(tmp_path):
    with make_client(
        tmp_path, public_url="https://llmops.example.com/", allowed_hosts="team.internal.example"
    ) as c:
        for host in ("llmops.example.com", "team.internal.example"):
            assert c.get(STATUS, headers={"host": host}).status_code == 200
        assert c.get(STATUS, headers={"host": "evil.example.com"}).status_code == 421


def test_cross_site_write_is_refused_and_same_site_write_works(web):
    body = {"client": "c_0123456789ab", "route": "/cart"}
    cross = {"origin": "https://evil.example.com"}
    assert web.post(WRITE, json=body, headers=cross).status_code == 403
    assert web.post(WRITE, json=body, headers={"origin": "null"}).status_code == 403
    same = {"origin": "http://testserver"}
    assert web.post(WRITE, json=body, headers=same).status_code != 403
    assert web.post(WRITE, json=body).status_code != 403  # no Origin: curl, scripts


def test_beacon_posts_from_other_sites_still_reach_ingest(web):
    r = web.post("/v1/ingest?key=nope", json=[], headers={"origin": "https://shop.example.com"})
    assert r.status_code == 401  # refused by the key check, not by the Origin check


def test_every_html_page_gets_a_csp_and_all_responses_the_basic_headers(web):
    index = web.get("/index.html")
    assert "default-src 'self'" in index.headers["content-security-policy"]
    spa = web.get("/apps/shop")
    assert "default-src 'self'" in spa.headers["content-security-policy"]
    docs = web.get("/docs")
    assert docs.headers["content-security-policy"] == web_guard.FRAME_ONLY_CSP
    for r in (index, spa, docs, web.get(STATUS), web.get("/healthz")):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"


def test_old_trace_page_gets_a_script_free_csp(web):
    r = web.get("/ui/traces/" + "a" * 32)
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["content-security-policy"] == web_guard.TRACE_CSP
    assert "script" not in r.headers["content-security-policy"]
