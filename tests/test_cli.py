"""Phase 11: GET /v1/services, `.env` bootstrap, `llmops init`, `llmops doctor`, demo plan."""

from __future__ import annotations

import os
from types import SimpleNamespace

import httpx
import pytest
from typer.testing import CliRunner

from llmops_cli import demo, doctor, init_cmd, stack
from llmops_cli.main import app as cli_app
from llmops_server.schemas import parse_event
from llmops_server.services import ServiceTracker
from tests.conftest import API_KEY, AUTH, make_events


# ---- GET /v1/services -----------------------------------------------------------------------
def test_services_requires_key_and_counts_events(client, service):
    assert client.get("/v1/services").status_code == 401
    assert client.get("/v1/services", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/v1/services", headers=AUTH).json()["services"] == []
    client.post("/v1/ingest", json=make_events(service), headers=AUTH)
    rows = client.get("/v1/services", headers=AUTH).json()["services"]
    row = next(r for r in rows if r["service"] == service)
    assert row["env"] == "test" and row["events"]["span"] == 1 and row["events"]["llm"] == 1
    assert row["first_seen"] <= row["last_seen"]


def test_service_tracker_is_capped():
    tracker = ServiceTracker(max_pairs=2)
    ev = make_events("a")[0]
    tracker.record(parse_event({**ev, "service": s}) for s in ("a", "b", "c", "a"))
    assert {r["service"] for r in tracker.snapshot()} == {"a", "b"}
    assert next(r for r in tracker.snapshot() if r["service"] == "a")["events"]["span"] == 2


# ---- .env bootstrap + compose ------------------------------------------------------------------
def test_env_file_created_once_with_random_secrets(tmp_path, monkeypatch):
    for key in stack.GENERATED_KEYS:
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / ".env"
    assert stack.ensure_env_file(path)
    text = path.read_text()
    values = dict(
        line.split("=", 1) for line in text.splitlines() if "=" in line and line[0] != "#"
    )
    assert all(len(values[k]) >= 20 for k in stack.GENERATED_KEYS)
    assert len({values[k] for k in stack.GENERATED_KEYS}) == len(stack.GENERATED_KEYS)
    assert not stack.ensure_env_file(path) and path.read_text() == text  # never overwritten
    monkeypatch.setenv("LLMOPS_API_KEY", "already-set")
    stack.load_dotenv(path)
    assert os.environ["LLMOPS_API_KEY"] == "already-set"  # real env wins
    assert os.environ["LLMOPS_GRAFANA_ADMIN_PASSWORD"] == values["LLMOPS_GRAFANA_ADMIN_PASSWORD"]


def test_missing_compose_file_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(cli_app, ["down"])
    assert result.exit_code == 1 and "compose file not found" in result.output


# ---- llmops init ---------------------------------------------------------------------------------
def test_init_detects_demo_app_fastapi_and_celery():
    result = CliRunner().invoke(cli_app, ["init", "examples/demo_app", "--service", "shop"])
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "detected: fastapi, celery" in out
    assert 'lo.init(service="shop")' in out
    assert "lo.instrument_fastapi(app)" in out and "lo.instrument_celery(celery_app)" in out
    assert "LLMOPS_URL=" in out and "LLMOPS_API_KEY=" in out


def test_init_detects_llm_sdks_and_skips_venv(tmp_path):
    (tmp_path / "requirements.txt").write_text("groq==0.9\nrequests\n")
    (tmp_path / "bot.py").write_text("from openai import OpenAI\n")
    venv = tmp_path / ".venv" / "lib"
    venv.mkdir(parents=True)
    (venv / "x.py").write_text("app = FastAPI()\nimport anthropic\n")
    found = init_cmd.detect(tmp_path)
    assert not found.fastapi and "anthropic" not in found.llm
    lines = "\n".join(init_cmd.snippet(found, "bot"))
    assert 'provider="openai"' in lines and 'provider="groq"' in lines


def test_init_plain_project_and_service_name(tmp_path):
    proj = tmp_path / "My Cool_App!"
    proj.mkdir()
    result = CliRunner().invoke(cli_app, ["init", str(proj)])
    assert result.exit_code == 0 and "plain Python" in result.stdout
    assert 'lo.init(service="my-cool_app")' in result.stdout
    assert CliRunner().invoke(cli_app, ["init", str(proj / "nope")]).exit_code == 1


# ---- llmops doctor ----------------------------------------------------------------------------
@pytest.fixture
def doctor_env(client, monkeypatch, tmp_path):
    """doctor talks to the test server through httpx.get; a non-local URL skips Grafana checks."""
    monkeypatch.chdir(tmp_path)  # no .env here

    def get(url, headers=None, timeout=None, **kw):
        return client.get(httpx.URL(url).path, headers=headers or {})

    monkeypatch.setattr(doctor.httpx, "get", get)
    monkeypatch.setenv("LLMOPS_URL", "http://llmops.test")
    monkeypatch.setenv("LLMOPS_API_KEY", API_KEY)
    monkeypatch.setenv("LLMOPS_SERVICE", "unit")
    return client


def test_doctor_fails_until_events_arrive(doctor_env, service):
    first = CliRunner().invoke(cli_app, ["doctor"])
    assert first.exit_code == 1 and "events arriving" in first.stdout and "FAIL" in first.stdout
    doctor_env.post("/v1/ingest", json=make_events(service), headers=AUTH)
    ok = CliRunner().invoke(cli_app, ["doctor", "--service", service])
    assert ok.exit_code == 0, ok.stdout
    assert f"{service} / test" in ok.stdout and "all good" in ok.stdout
    missing = CliRunner().invoke(cli_app, ["doctor", "--service", "other"])
    assert missing.exit_code == 1 and "events from 'other'" in missing.stdout


def test_doctor_wrong_key_and_server_down(doctor_env, monkeypatch):
    monkeypatch.setenv("LLMOPS_API_KEY", "wrong")
    bad_key = CliRunner().invoke(cli_app, ["doctor"])
    assert bad_key.exit_code == 1 and "401" in bad_key.stdout

    def down(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(doctor.httpx, "get", down)
    result = CliRunner().invoke(cli_app, ["doctor"])
    assert result.exit_code == 1 and "server reachable" in result.stdout


def test_doctor_local_stack_checks_are_warnings(monkeypatch):
    def get(url, **kw):
        if "targets" in url:
            data = {"data": {"activeTargets": [{"health": "up"}]}}
            return SimpleNamespace(json=lambda: data)
        return SimpleNamespace(json=lambda: {"database": "failing"})  # running but unhealthy

    monkeypatch.setattr(doctor.httpx, "get", get)
    results = {r.name: r.status for r in doctor.check_local_stack()}
    assert results == {"prometheus scraping": "OK", "grafana": "WARN"}


def test_doctor_skips_advanced_tools_that_are_not_started(monkeypatch):
    def get(url, **kw):
        raise httpx.ConnectError("refused")  # core mode: Prometheus and Grafana are not running

    monkeypatch.setattr(doctor.httpx, "get", get)
    results = {r.name: (r.status, r.detail) for r in doctor.check_local_stack()}
    assert {s for s, _ in results.values()} == {"SKIP"}
    assert "llmops up --advanced" in results["grafana"][1]


def test_up_profiles_and_down_stops_every_profile(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    monkeypatch.setattr(stack.subprocess, "call", lambda cmd, **kw: calls.append(cmd) or 0)
    monkeypatch.setattr(stack, "ensure_env_file", lambda: False)
    monkeypatch.setattr(stack, "compose_file", lambda: tmp_path / "compose.yml")
    stack.up(quiet=True)
    stack.up(demo=True, advanced=True, quiet=True)
    stack.down()
    profiles = [[c[i + 1] for i, a in enumerate(c) if a == "--profile"] for c in calls]
    assert profiles == [[], ["advanced", "demo"], ["advanced", "demo"]]


# ---- llmops demo ------------------------------------------------------------------------------
def test_demo_plan_and_env():
    reqs = demo.plan(20)
    paths = [p for p, _ in reqs]
    assert ("/error", 500) in reqs and ("/llm?prompt=[429]+busy", 502) in reqs
    assert any(p.startswith("/enqueue/") for p in paths) and "/llm?stream=true" in paths
    assert demo.plan(20) == reqs  # deterministic
    env = demo.demo_env(stack.urls())
    assert env["LLMOPS_JUDGE_MODEL"] == "fake-judge" and env["LLMOPS_DEMO_REDIS_URL"].startswith(
        "redis://"
    )
