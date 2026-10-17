"""Phase 13: opt-in trace propagation and the two independent example services."""

from __future__ import annotations

import importlib

import httpx
import pytest
from fastapi.testclient import TestClient

import llmops_toolkit as lo
from examples.fake_llm import app as fake
from llmops_toolkit import context
from llmops_toolkit.config import Settings
from tests.test_infra import events_of, sdk  # noqa: F401 - fixture


def _capture() -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_trace_header_only_for_opted_in_hosts(sdk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lo, "_settings", Settings(propagate_hosts="jobboard, api.internal:8080"))
    client, seen = _capture()
    with lo.span("root") as root:
        client.get("http://jobboard/jobs")
        client.get("http://api.internal:8080/x")
        client.get("http://api.internal:9090/x")  # port not listed
        client.get("https://api.groq.com/openai/v1/chat")  # third party: never
    spans = [e for e in events_of(sdk, "span") if e["kind"] == "http_client"]
    headers = [r.headers.get(context.HEADER) for r in seen]
    assert headers[2] is None and headers[3] is None
    for header, sp in zip(headers[:2], spans[:2], strict=True):
        trace_id, parent = context.parse_header(header)
        assert trace_id == root.trace_id and parent == sp["span_id"]  # client span is the parent


def test_no_propagation_by_default_or_outside_a_trace(sdk, monkeypatch):  # noqa: F811
    client, seen = _capture()
    with lo.span("root"):
        client.get("http://jobboard/jobs")  # default: no hosts
    monkeypatch.setattr(lo, "_settings", Settings(propagate_hosts="jobboard"))
    client.get("http://jobboard/jobs")  # no active trace
    assert all(context.HEADER not in r.headers for r in seen)


@pytest.fixture
def jobboard(monkeypatch):
    monkeypatch.setenv("LLMOPS_URL", "")  # the module calls lo.init() on import
    monkeypatch.setenv("LLMOPS_SERVICE", "jobboard")
    fake_client = TestClient(fake.app)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, json=None, timeout=None, **kw: fake_client.post(
            "/v1/chat/completions", json=json
        ),
    )
    mod = importlib.import_module("examples.jobboard.app")
    return TestClient(mod.app)


def test_jobboard_endpoints(jobboard):
    assert [j["id"] for j in jobboard.get("/jobs", params={"skill": "python"}).json()] == [1, 2, 4]
    assert jobboard.get("/jobs/3").json()["skills"] == ["sql", "dashboards"]
    assert jobboard.get("/jobs/99").status_code == 404
    r = jobboard.post("/match", json={"resume": "python rag projects"})
    assert r.status_code == 200 and r.json()["advice"] == fake.REPLY
    assert lo.get_settings().service == "jobboard"  # name came from the environment only


def test_example_services_use_only_the_public_api():
    from pathlib import Path

    public = {"init", "instrument_fastapi", "instrument_celery", "track_llm", "span"}
    for path in ("examples/jobboard/app.py", "examples/research_agent/agent.py"):
        src = Path(path).read_text(encoding="utf-8")
        used = {w.split("(")[0] for w in src.split("lo.")[1:]}
        assert used <= public, (path, used - public)
        assert "llmops_toolkit." not in src.replace("import llmops_toolkit as lo", "")
