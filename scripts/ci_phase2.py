"""Phase 2 checks: ingest contract, rows in Postgres, metrics, Loki line, rejected counter."""

from __future__ import annotations

import gzip
import json
import secrets
import subprocess
import time
from collections.abc import Callable

import httpx
from ci_lib import API_KEY, COMPOSE, LOKI, SERVER, check

CI_SERVICE = "ci-check"
TRACE = secrets.token_hex(16)
RUN_ID = "ci-" + secrets.token_hex(4)
AUTH = {"Authorization": f"Bearer {API_KEY}"}


def sample_events() -> list[dict]:
    now = time.time()
    base = {"service": CI_SERVICE, "env": "ci"}
    return [
        {
            **base,
            "type": "span",
            "trace_id": TRACE,
            "span_id": secrets.token_hex(8),
            "parent_id": None,
            "name": "GET /ping",
            "kind": "http_server",
            "start_ts": now,
            "duration_ms": 12.5,
            "status": "ok",
            "attrs": {"http.route": "/ping", "http.method": "GET", "http.status": 200},
        },
        {
            **base,
            "type": "llm",
            "ts": now,
            "trace_id": TRACE,
            "span_id": secrets.token_hex(8),
            "provider": "fake",
            "model": "fake-model",
            "prompt_version": "v1",
            "input_tokens": 100,
            "output_tokens": 50,
            "cost_usd": 0.001,
            "latency_ms": 300,
            "ttft_ms": None,
            "streaming": False,
            "error": None,
        },
        {
            **base,
            "type": "log",
            "ts": now,
            "trace_id": TRACE,
            "span_id": None,
            "level": "INFO",
            "msg": "ci check log line",
            "logger": "ci",
            "fields": {},
        },
        {
            **base,
            "type": "task",
            "ts": now,
            "task": "ci_task",
            "state": "success",
            "duration_ms": 20,
            "retries": 0,
            "queue": "default",
            "trace_id": TRACE,
        },
        {**base, "type": "queue", "ts": now, "queue": "default", "depth": 3},
        {
            **base,
            "type": "eval",
            "ts": now,
            "run_id": RUN_ID,
            "case_id": "q1",
            "evaluator": "keyword_match",
            "value": 1.0,
            "raw": None,
            "passed": True,
            "reason": None,
            "prompt_version": "v1",
            "mode": "offline",
            "trace_id": TRACE,
            "git_sha": None,
        },
    ]


def ingest(body: bytes, headers: dict | None = None) -> httpx.Response:
    return httpx.post(
        f"{SERVER}/v1/ingest",
        content=body,
        headers=AUTH if headers is None else headers,
        timeout=10,
    )


def expect_status(name: str, body: bytes, status: int, headers: dict | None = None) -> None:
    def run() -> str | None:
        got = ingest(body, headers).status_code
        return None if got == status else f"expected {status}, got {got}"

    check(name, run)


def metric_value(name: str, *label_parts: str) -> float:
    for line in httpx.get(f"{SERVER}/metrics", timeout=5).text.splitlines():
        if line.startswith(name + "{") and all(p in line for p in label_parts):
            return float(line.rsplit(" ", 1)[1])
    return 0.0


def psql_count(sql: str) -> int:
    out = subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "llmops",
            "-d",
            "llmops",
            "-tA",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return int(out)


def rows_exist(table: str, where: str) -> Callable[[], str | None]:
    def run() -> str | None:
        n = psql_count(f"SELECT count(*) FROM {table} WHERE {where}")
        return None if n >= 1 else f"no rows in {table}"

    return run


def metric_present(name: str, *parts: str) -> Callable[[], str | None]:
    def run() -> str | None:
        return None if metric_value(name, *parts) > 0 else f"{name}{parts} not > 0"

    return run


def loki_has_line() -> str | None:
    now_ns = int(time.time() * 1e9)
    params = {
        "query": f'{{service="{CI_SERVICE}"}} |= "{TRACE}"',
        "limit": "5",
        "start": str(now_ns - 3600 * 10**9),
        "end": str(now_ns + 60 * 10**9),
    }
    data = httpx.get(f"{LOKI}/loki/api/v1/query_range", params=params, timeout=10).json()
    return None if data["data"]["result"] else "no log line in Loki yet"


def run() -> None:
    events = sample_events()
    expect_status("ingest without key -> 401", b"[]", 401, headers={})
    expect_status("ingest bad JSON -> 400", b"not json", 400)
    expect_status("ingest 501 events -> 413", json.dumps([{}] * 501).encode(), 413)
    expect_status(
        "ingest gzip 6 events -> 202",
        gzip.compress(json.dumps(events).encode()),
        202,
        headers={**AUTH, "Content-Encoding": "gzip"},
    )
    check("postgres spans row", rows_exist("spans", f"trace_id='{TRACE}'"))
    check("postgres llm_calls row", rows_exist("llm_calls", f"trace_id='{TRACE}'"))
    check("postgres tasks row", rows_exist("tasks", f"trace_id='{TRACE}'"))
    check("postgres eval_runs row", rows_exist("eval_runs", f"run_id='{RUN_ID}'"))
    check("postgres eval_scores row", rows_exist("eval_scores", f"run_id='{RUN_ID}'"))
    svc = f'service="{CI_SERVICE}"'
    check("metric llm_tokens_total", metric_present("llm_tokens_total", svc, 'direction="input"'))
    check("metric http_requests_total", metric_present("http_requests_total", svc, 'route="/ping"'))
    check("metric celery_queue_depth", metric_present("celery_queue_depth", svc))
    check("metric llmops_eval_score", metric_present("llmops_eval_score", svc))
    check("loki log line queryable", loki_has_line)
    before = metric_value("llmops_events_rejected_total", 'reason="unknown_type"')
    bad = json.dumps([{"type": "mystery", "service": CI_SERVICE, "env": "ci"}]).encode()

    def rejected_increments() -> str | None:
        r = ingest(bad)
        if r.status_code != 202 or r.json()["rejected"] != 1:
            return f"unexpected response {r.status_code} {r.text[:100]}"
        after = metric_value("llmops_events_rejected_total", 'reason="unknown_type"')
        return None if after > before else "rejected counter did not increment"

    check("rejected counter increments", rejected_increments)
