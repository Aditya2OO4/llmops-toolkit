from __future__ import annotations

import os
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server.config import ServerSettings
from llmops_server.main import create_app
from llmops_server.registry import REGISTRY

API_KEY = "test-key"
BEACON_KEY = "test-beacon-key-0123456789"
AUTH = {"Authorization": f"Bearer {API_KEY}"}
TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def make_events(service: str) -> list[dict]:
    base = {"service": service, "env": "test"}
    return [
        {
            **base,
            "type": "span",
            "trace_id": TRACE,
            "span_id": "00f067aa0ba902b7",
            "parent_id": None,
            "name": "POST /apply",
            "kind": "http_server",
            "start_ts": 1760000000.12,
            "duration_ms": 412.5,
            "status": "ok",
            "attrs": {"http.route": "/apply", "http.method": "POST", "http.status": 200},
        },
        {
            **base,
            "type": "llm",
            "ts": 1760000000.5,
            "trace_id": TRACE,
            "span_id": "b7ad6b7169203331",
            "provider": "groq",
            "model": "llama-3.3-70b",
            "prompt_version": "v3",
            "input_tokens": 812,
            "output_tokens": 240,
            "cost_usd": 0.00041,
            "latency_ms": 930,
            "ttft_ms": 210,
            "streaming": True,
            "error": None,
        },
        {
            **base,
            "type": "log",
            "ts": 1760000000.6,
            "trace_id": TRACE,
            "span_id": None,
            "level": "INFO",
            "msg": "applied",
            "logger": "app",
            "fields": {"k": 1},
        },
        {
            **base,
            "type": "task",
            "ts": 1760000001.0,
            "task": "send_email",
            "state": "success",
            "duration_ms": 120,
            "retries": 0,
            "queue": "default",
            "trace_id": TRACE,
        },
        {**base, "type": "queue", "ts": 1760000002.0, "queue": "default", "depth": 7},
        {
            **base,
            "type": "eval",
            "ts": 1760000003.0,
            "run_id": f"run-{uuid.uuid4().hex[:8]}",
            "case_id": "q1",
            "evaluator": "keyword_match",
            "value": 0.75,
            "raw": 4.0,
            "passed": True,
            "reason": None,
            "prompt_version": "v3",
            "mode": "offline",
            "trace_id": TRACE,
            "git_sha": None,
        },
    ]


@pytest.fixture(autouse=True)
def _sdk_clean():
    environ = dict(os.environ)  # CLI commands load .env into os.environ; undo that
    yield
    os.environ.clear()
    os.environ.update(environ)
    from llmops_toolkit import _runtime

    _runtime.shutdown(0.5)
    import logging

    from llmops_toolkit.instrumentation.logs import LlmopsHandler

    root = logging.getLogger()
    for h in [h for h in root.handlers if isinstance(h, LlmopsHandler)]:
        root.removeHandler(h)


@pytest.fixture
def service() -> str:
    return f"svc-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def loki_calls() -> list[httpx.Request]:
    return []


@pytest.fixture
def client(tmp_path, loki_calls):
    def handler(request: httpx.Request) -> httpx.Response:
        loki_calls.append(request)
        return httpx.Response(204)

    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'test.db'}",
        loki_url="http://loki.test",
        api_key=API_KEY,
        beacon_key=BEACON_KEY,
        retention_interval_s=0,  # tests use 2025 timestamps; retention tested on its own
        insights_interval_s=0,  # tests run the evaluator themselves with a fixed clock
        notify_interval_s=0,  # tests run the alert round themselves
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(handler))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c
