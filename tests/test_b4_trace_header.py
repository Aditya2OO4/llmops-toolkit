"""review-1 F-023: the incoming trace header and the echoed one can each be turned off."""

from __future__ import annotations

from fastapi.testclient import TestClient

from llmops_toolkit.config import Settings
from tests.test_instrumentation import FakeClient, build_app, flush
from tests.test_sdk_core import start

TRACE, PARENT = "a" * 32, "b" * 16


def run(**settings) -> tuple[dict, dict]:
    client = FakeClient()
    start(client, **settings)
    resp = TestClient(build_app()).get("/items/1", headers={"x-llmops-trace": f"{TRACE}-{PARENT}"})
    (http,) = [e for e in flush(client) if e["type"] == "span" and e["kind"] == "http_server"]
    return http, dict(resp.headers)


def test_defaults_continue_the_incoming_trace_and_echo_the_header():
    assert Settings().accept_trace_header and Settings().echo_trace_header
    http, headers = run()
    assert http["trace_id"] == TRACE and http["parent_id"] == PARENT
    assert headers["x-llmops-trace"].startswith(TRACE)


def test_accept_off_starts_a_new_trace():
    http, headers = run(accept_trace_header=False)
    assert http["trace_id"] != TRACE and http["parent_id"] is None
    assert "x-llmops-trace" in headers  # echo is its own switch


def test_echo_off_sends_no_header_but_still_continues_the_trace():
    http, headers = run(echo_trace_header=False)
    assert http["trace_id"] == TRACE
    assert "x-llmops-trace" not in headers
