from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import llmops_toolkit as lo
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime
from llmops_toolkit.instrumentation.logs import LlmopsHandler
from tests.test_sdk_core import FakeClient, start


def build_app(**kw) -> FastAPI:
    app = FastAPI()
    log = logging.getLogger("tests.app")

    @app.get("/items/{item_id}")
    def item(item_id: int):
        log.warning("fetching %s", item_id, extra={"item": item_id})
        with lo.span("db_lookup", kind="db"):
            pass
        return {"id": item_id}

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    @app.get("/teapot")
    def teapot():
        raise HTTPException(status_code=503, detail="down")

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    lo.instrument_fastapi(app, **kw)
    return app


@pytest.fixture
def sdk():
    client = FakeClient()
    start(client, log_level="DEBUG")
    from llmops_toolkit.config import Settings
    from llmops_toolkit.instrumentation import logs

    logs.install(Settings(service="sdk-test", url="http://x", api_key="k", log_level="DEBUG"))
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.DEBUG)
    yield client
    root.setLevel(old)
    for h in [h for h in root.handlers if isinstance(h, LlmopsHandler)]:
        root.removeHandler(h)


def flush(client) -> list[dict]:
    _runtime.shutdown(2.0)
    return client.events


def test_one_request_gives_span_and_log_sharing_one_trace_id(sdk):
    resp = TestClient(build_app()).get("/items/42")
    assert resp.status_code == 200
    events = flush(sdk)
    for e in events:
        parse_event(e)  # everything sent is valid against the real server schema
    spans = {e["name"]: e for e in events if e["type"] == "span"}
    logs = [e for e in events if e["type"] == "log" and e["logger"] == "tests.app"]
    http = spans["GET /items/{item_id}"]
    assert http["kind"] == "http_server" and http["parent_id"] is None
    skip = ("client.", "code.")  # Guard visitor id and the App map location have their own tests
    attrs = {k: v for k, v in http["attrs"].items() if not k.startswith(skip)}
    assert attrs == {"http.route": "/items/{item_id}", "http.method": "GET", "http.status": 200}
    assert http["attrs"]["client.id"].startswith("c_")  # Guard: hashed visitor id
    assert spans["db_lookup"]["parent_id"] == http["span_id"]
    assert len(logs) == 1 and logs[0]["trace_id"] == http["trace_id"]
    assert logs[0]["span_id"] == http["span_id"] and logs[0]["fields"] == {"item": 42}
    assert resp.headers["x-llmops-trace"] == f"{http['trace_id']}-{http['span_id']}"


def test_route_label_is_template_not_raw_path(sdk):
    client = TestClient(build_app())
    for i in (1, 2, 3):
        client.get(f"/items/{i}")
    routes = {
        e["attrs"]["http.route"]
        for e in flush(sdk)
        if e["type"] == "span" and e["kind"] == "http_server"
    }
    assert routes == {"/items/{item_id}"}


def test_unmatched_path_is_unknown(sdk):
    TestClient(build_app()).get("/nope/12345")
    (e,) = [e for e in flush(sdk) if e["type"] == "span"]
    assert e["attrs"]["http.route"] == "unknown" and e["attrs"]["http.status"] == 404
    parse_event(e)


def test_unhandled_exception_is_500_error_span_and_still_raised(sdk):
    with pytest.raises(RuntimeError):
        TestClient(build_app()).get("/boom")
    (e,) = [e for e in flush(sdk) if e["type"] == "span"]
    assert e["status"] == "error" and e["attrs"]["http.status"] == 500
    assert e["attrs"]["error.type"] == "RuntimeError"


def test_5xx_response_marks_span_error(sdk):
    TestClient(build_app()).get("/teapot")
    (e,) = [e for e in flush(sdk) if e["type"] == "span"]
    assert e["status"] == "error" and e["attrs"]["http.status"] == 503


def test_excluded_paths_are_not_traced(sdk):
    TestClient(build_app()).get("/healthz")
    assert [e for e in flush(sdk) if e["type"] == "span"] == []


def test_incoming_trace_header_continues_the_trace(sdk):
    trace, parent = "a" * 32, "b" * 16
    TestClient(build_app()).get("/items/1", headers={"x-llmops-trace": f"{trace}-{parent}"})
    http = next(e for e in flush(sdk) if e["type"] == "span" and e["kind"] == "http_server")
    assert http["trace_id"] == trace and http["parent_id"] == parent


def test_instrument_twice_adds_one_span_per_request(sdk):
    app = build_app()
    lo.instrument_fastapi(app)
    TestClient(app).get("/items/1")
    assert len([e for e in flush(sdk) if e.get("name") == "GET /items/{item_id}"]) == 1


def test_app_works_without_init():
    _runtime.shutdown()
    resp = TestClient(build_app()).get("/items/7")
    assert resp.status_code == 200 and "x-llmops-trace" not in resp.headers


def test_instrument_never_raises_on_bad_app():
    lo.instrument_fastapi(object())  # no add_middleware / state: must be swallowed


def test_sdk_failure_does_not_break_requests(sdk, monkeypatch):
    monkeypatch.setattr(_runtime, "emit", lambda e: (_ for _ in ()).throw(RuntimeError("sdk bug")))
    assert TestClient(build_app()).get("/items/1").status_code == 200


# ---- log handler ------------------------------------------------------------
def test_log_levels_exception_and_no_feedback(sdk):
    log = logging.getLogger("tests.levels")
    log.debug("d")
    log.critical("c")
    try:
        raise ValueError("oops")
    except ValueError:
        log.exception("failed")
    logging.getLogger("llmops_toolkit").warning("sdk internal")  # must not be forwarded
    logging.getLogger("httpx").warning("http internal")
    events = [e for e in flush(sdk) if e["type"] == "log"]
    by_msg = {e["msg"].split("\n")[0]: e for e in events}
    assert by_msg["d"]["level"] == "DEBUG" and by_msg["c"]["level"] == "CRITICAL"
    assert "ValueError: oops" in by_msg["failed"]["msg"] and by_msg["failed"]["level"] == "ERROR"
    assert "sdk internal" not in by_msg and "http internal" not in by_msg
    assert all(e["trace_id"] is None for e in events)  # outside any span
    for e in events:
        parse_event(e)


def test_init_installs_one_handler_and_respects_capture_logs():
    root = logging.getLogger()
    try:
        lo.init(service="sdk-test", url="http://127.0.0.1:1")
        lo.init(service="sdk-test", url="http://127.0.0.1:1")
        assert len([h for h in root.handlers if isinstance(h, LlmopsHandler)]) == 1
        lo.init(service="sdk-test", url="http://127.0.0.1:1", capture_logs=False)
        assert not [h for h in root.handlers if isinstance(h, LlmopsHandler)]
    finally:
        for h in [h for h in root.handlers if isinstance(h, LlmopsHandler)]:
            root.removeHandler(h)
