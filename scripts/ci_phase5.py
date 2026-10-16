"""Phase 5 checks: one trace spans HTTP -> publish -> Celery task (prefork worker) -> DB + HTTP
client spans, and the Celery metrics (task duration, queue depth) have data."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase1 import service_healthy
from ci_phase2 import psql_count
from ci_phase4 import SERVICE, _free_port, _prom_via_grafana

REDIS_PORT = os.getenv("LLMOPS_REDIS_PORT", "6379")


def _enqueue_via_demo_api(item_id: int) -> str:
    """Run the demo API under uvicorn, hit /enqueue/<id>, return the request's trace id."""
    port = _free_port()
    env = {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": "ci",
        "LLMOPS_DEMO_REDIS_URL": f"redis://127.0.0.1:{REDIS_PORT}/0",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "examples.demo_app.app:app", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base}/healthz", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise AssertionError("demo app did not start")
        resp = httpx.get(f"{base}/enqueue/{item_id}", timeout=15)
        resp.raise_for_status()
        trace = resp.headers.get("x-llmops-trace", "").split("-")[0]
        time.sleep(12)  # let the worker run the task and the queue poller tick (8 s) + flush
        return trace
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def sql_at_least(sql: str, minimum: int = 1) -> Callable[[], str | None]:
    def run() -> str | None:
        n = psql_count(sql)
        return None if n >= minimum else f"got {n}, need >= {minimum}: {sql[:120]}"

    return run


def run() -> None:
    check("demo-worker (celery prefork) healthy", service_healthy("demo-worker"))
    trace = _enqueue_via_demo_api(5)
    check("enqueue returned a trace id", lambda: None if len(trace) == 32 else "no trace header")

    spans = f"FROM spans WHERE trace_id='{trace}' AND service='{SERVICE}'"
    check(
        "http_server span /enqueue/{item_id}",
        sql_at_least(
            f"SELECT count(*) {spans} AND kind='http_server' "
            "AND attrs->>'http.route'='/enqueue/{item_id}'"
        ),
    )
    check(
        "publish span in trace",
        sql_at_least(
            f"SELECT count(*) {spans} AND kind='task' AND name='publish demo.process_item'"
        ),
    )
    check(
        "worker task span in trace",
        sql_at_least(f"SELECT count(*) {spans} AND kind='task' AND name='task demo.process_item'"),
    )
    check(
        "db spans in trace (CREATE/INSERT/SELECT)",
        sql_at_least(f"SELECT count(*) {spans} AND kind='db'", 3),
    )
    check(
        "http_client span in trace", sql_at_least(f"SELECT count(*) {spans} AND kind='http_client'")
    )

    def linked(child: str, parent: str) -> Callable[[], str | None]:
        return sql_at_least(
            "SELECT count(*) FROM spans c JOIN spans p "
            "ON c.parent_id = p.span_id AND c.trace_id = p.trace_id "
            f"WHERE c.trace_id='{trace}' AND {child} AND {parent}"
        )

    http = "p.kind='http_server'"
    publish = "p.name='publish demo.process_item'"
    task = "p.name='task demo.process_item'"
    check("publish span is child of http span", linked("c.name='publish demo.process_item'", http))
    check("task span is child of publish span", linked("c.name='task demo.process_item'", publish))
    check("db span is child of task span", linked("c.kind='db'", task))
    check("http_client span is child of task span", linked("c.kind='http_client'", task))

    check(
        "task events: started + success in trace",
        sql_at_least(
            f"SELECT count(*) FROM tasks WHERE trace_id='{trace}' AND service='{SERVICE}' "
            "AND state IN ('started','success')",
            2,
        ),
    )
    svc = f'service="{SERVICE}"'
    check(
        "metric celery_task_duration_seconds",
        _prom_via_grafana(f"celery_task_duration_seconds_count{{{svc}}}"),
    )
    check(
        "metric celery_task_total success",
        _prom_via_grafana(f'celery_task_total{{{svc},state="success"}}'),
    )
    check("metric celery_queue_depth", _prom_via_grafana(f"celery_queue_depth{{{svc}}}"))
