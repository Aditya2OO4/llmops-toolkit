"""Sign-in for the screens (owner decisions 2026-12-15): one shared password, everyone signs in."""

from __future__ import annotations

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from llmops_cli import stack
from llmops_cli.main import app as cli_app
from llmops_server import local_only, serve, ui_auth
from llmops_server.api_ui import spa
from llmops_server.config import ServerSettings
from llmops_server.main import create_app

API = "api-key-for-tests-0123456"
PASSWORD = "correct horse battery"
HASH = ui_auth.hash_password(PASSWORD)
REMOTE, LOCAL = ("203.0.113.7", 50000), ("127.0.0.1", 50000)


def make(tmp_path, peer=REMOTE, **kw) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'l.db'}",
        loki_url="",
        api_key=API,
        retention_interval_s=0,
        insights_interval_s=0,
        notify_interval_s=0,
        **{"ui_password_hash": HASH, **kw},
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    return TestClient(app, client=peer, follow_redirects=False)


def sign_in(c: TestClient, password: str = PASSWORD) -> httpx.Response:
    return c.post("/api/v1/auth/login", json={"password": password})


def test_hash_round_trip_and_format():
    assert ui_auth.verify_password(PASSWORD, HASH)
    assert not ui_auth.verify_password("wrong password!", HASH)
    assert not ui_auth.verify_password(PASSWORD, "not-a-hash")
    assert PASSWORD not in HASH and "$" not in HASH  # docker compose reads `$` in .env
    assert ui_auth.hash_password(PASSWORD) != HASH  # a fresh salt each time


def test_session_cookie_is_signed_and_expires():
    cookie = ui_auth.make_session(HASH, now=1000)
    assert ui_auth.session_ok(cookie, HASH, now=1000 + 3600, max_age_s=7200)
    assert not ui_auth.session_ok(cookie, HASH, now=1000 + 7201, max_age_s=7200)  # expired
    assert not ui_auth.session_ok("1000.forged", HASH, now=1000, max_age_s=7200)
    issued, _, mac = cookie.partition(".")
    assert not ui_auth.session_ok(f"{int(issued) + 1}.{mac}", HASH, now=1001, max_age_s=7200)
    other = ui_auth.hash_password("another password 123")
    assert not ui_auth.session_ok(cookie, other, now=1000, max_age_s=7200)  # new password: out


def test_attempts_block_per_caller_and_in_total():
    a = ui_auth.Attempts(per_caller=2, total=3, window_s=60)
    a.failed("x", now=0)
    a.failed("x", now=1)
    assert a.blocked("x", now=2) and not a.blocked("y", now=2)
    a.failed("y", now=3)
    assert a.blocked("z", now=4)  # three in total
    assert not a.blocked("x", now=62)  # the minute has passed


@pytest.mark.parametrize("peer", [REMOTE, LOCAL])
def test_everything_private_needs_a_session_even_locally(tmp_path, peer):
    with make(tmp_path, peer) as c:
        r = c.get("/api/v1/apps")
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
        assert c.get("/metrics").status_code == 401
        assert c.get("/openapi.json").status_code == 401
        page = c.get("/ui/traces/abc?x=1")
        assert page.status_code == 303
        assert page.headers["location"] == "/login?next=%2Fui%2Ftraces%2Fabc%3Fx%3D1"
        assert c.post("/api/v1/apps/demo/insights/x/snooze").status_code == 401
        # what other machines need is unchanged
        assert c.get("/healthz").status_code == 200
        assert c.get("/guard.js").status_code == 200
        assert c.post("/v1/ingest", json={}).status_code == 401  # API key, not a session
        assert c.get("/api/v1/auth/status").json() == {"required": True, "signed_in": False}


def test_the_page_shell_loads_without_a_session_so_login_can_show(tmp_path):
    with make(tmp_path) as c:
        if not (spa.DEFAULT_DIR / "index.html").is_file():
            pytest.skip("no UI build in llmops_server/static")
        for path in ("/", "/login", "/apps/demo"):
            r = c.get(path)
            assert r.status_code == 200 and "text/html" in r.headers["content-type"], path


def test_sign_in_then_use_the_screens_from_another_machine(tmp_path):
    with make(tmp_path) as c:
        r = sign_in(c)
        assert r.status_code == 204
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=604800" in cookie
        assert "secure" not in cookie  # plain http in this test; https gets Secure
        assert c.get("/api/v1/auth/status").json() == {"required": True, "signed_in": True}
        assert c.get("/api/v1/apps").status_code == 200
        assert c.get("/metrics").status_code == 200
        assert c.get("/api/v1/setup/status").json()["api_key"] == API  # owner decision 4
        assert c.post("/api/v1/auth/logout").status_code == 204
        assert c.get("/api/v1/apps").status_code == 401


def test_wrong_password_and_too_many_tries(tmp_path):
    with make(tmp_path) as c:
        r = sign_in(c, "not the password")
        assert r.status_code == 401 and "not right" in r.json()["error"]["message"]
        for _ in range(4):
            sign_in(c, "not the password")
        r = sign_in(c)  # even the right one waits now
        assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
        assert r.headers["retry-after"] == "60"


def test_no_password_keeps_the_local_only_rules(tmp_path):
    with make(tmp_path, REMOTE, ui_password_hash="") as c:
        assert c.get("/api/v1/apps").status_code == 403  # local_only, as before
    with make(tmp_path, LOCAL, ui_password_hash="") as c:
        assert c.get("/api/v1/apps").status_code == 200
        assert c.get("/api/v1/auth/status").json() == {"required": False, "signed_in": True}
        assert sign_in(c).status_code == 400


def test_a_password_allows_listening_on_the_network():
    with_password = ServerSettings(ui_password_hash=HASH)
    assert serve.remote_ok(with_password) and not serve.remote_ok(ServerSettings())
    serve.check_bind("0.0.0.0", serve.remote_ok(with_password))  # no SystemExit


def test_every_server_route_is_behind_the_gate(tmp_path):
    # A new route must not become public by accident: it is either one the UI never shadows
    # (so the gate guards it) or one of the paths other machines legitimately need.
    with make(tmp_path) as c:
        for route in c.app.routes:
            if isinstance(route, APIRoute):
                p = route.path
                public = local_only.open_to_anyone(p) or p.startswith("/api/v1/auth/")
                assert spa.excluded(p) or public, p


def test_cli_password_saves_only_the_hash(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(stack, "ENV_FILE", tmp_path / ".env")
    (tmp_path / ".env").write_text("LLMOPS_API_KEY=k\n", encoding="utf-8")
    run = CliRunner().invoke
    r = run(cli_app, ["password"], input=f"{PASSWORD}\n{PASSWORD}\n")
    assert r.exit_code == 0, r.output
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "LLMOPS_API_KEY=k" in text and PASSWORD not in text
    stored = text.split("LLMOPS_UI_PASSWORD_HASH=")[1].strip()
    assert ui_auth.verify_password(PASSWORD, stored)
    # again: replaced, not added twice; --print leaves the file alone
    run(cli_app, ["password"], input=f"{PASSWORD}2\n{PASSWORD}2\n")
    assert (tmp_path / ".env").read_text(encoding="utf-8").count("LLMOPS_UI_PASSWORD_HASH=") == 1
    before = (tmp_path / ".env").read_text(encoding="utf-8")
    r = run(cli_app, ["password", "--print"], input=f"{PASSWORD}\n{PASSWORD}\n")
    assert "LLMOPS_UI_PASSWORD_HASH=scrypt:" in r.output
    assert (tmp_path / ".env").read_text(encoding="utf-8") == before
    assert run(cli_app, ["password"], input="short\nshort\n").exit_code == 1
    assert run(cli_app, ["password", "--off"]).exit_code == 0
    assert "LLMOPS_UI_PASSWORD_HASH" not in (tmp_path / ".env").read_text(encoding="utf-8")
