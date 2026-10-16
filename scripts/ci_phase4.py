"""Phase 4 checks: a real uvicorn demo app yields metric + log + span with one trace_id,
and Grafana has both dashboards loaded and can query http_requests_total for the demo."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time

import httpx
from ci_lib import API_KEY, GRAFANA, GRAFANA_AUTH, LOKI, SERVER, check
from ci_phase2 import rows_exist

SERVICE = "demo"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _drive_demo() -> tuple[str, str]:
    """Run the demo app under uvicorn, send traffic, return (trace_id of /items/7, error trace)."""
    port = _free_port()
    env = {**os.environ, "LLMOPS_URL": SERVER, "LLMOPS_API_KEY": API_KEY, "LLMOPS_ENV": "ci"}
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
        traces = {}
        for path in ("/items/1", "/items/2", "/items/7", "/slow", "/error"):
            r = httpx.get(base + path, timeout=10)
            traces[path] = r.headers.get("x-llmops-trace", "").split("-")[0]
        time.sleep(2.5)  # > SDK flush interval
        return traces["/items/7"], traces["/error"]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _loki_line(trace: str):
    def run() -> str | None:
        now = int(time.time() * 1e9)
        params = {
            "query": f'{{service="{SERVICE}"}} |= "{trace}"',
            "limit": "5",
            "start": str(now - 3600 * 10**9),
            "end": str(now + 60 * 10**9),
        }
        data = httpx.get(f"{LOKI}/loki/api/v1/query_range", params=params, timeout=10).json()
        return None if data["data"]["result"] else "no log line with that trace_id in Loki"

    return run


def _prom_via_grafana(query: str):
    def run() -> str | None:
        r = httpx.get(
            f"{GRAFANA}/api/datasources/proxy/uid/prometheus/api/v1/query",
            params={"query": query},
            auth=GRAFANA_AUTH,
            timeout=10,
        )
        result = r.json().get("data", {}).get("result", [])
        return None if result else f"no data for {query}"

    return run


def _dashboards_loaded() -> str | None:
    r = httpx.get(
        f"{GRAFANA}/api/search", params={"type": "dash-db"}, auth=GRAFANA_AUTH, timeout=10
    )
    titles = {d["title"] for d in r.json()}
    missing = {"LLMOps / Overview", "LLMOps / Backend"} - titles
    return None if not missing else f"missing dashboards: {sorted(missing)}"


def _dashboard_has_panels(uid: str):
    def run() -> str | None:
        r = httpx.get(f"{GRAFANA}/api/dashboards/uid/{uid}", auth=GRAFANA_AUTH, timeout=10)
        panels = r.json().get("dashboard", {}).get("panels", [])
        return None if len(panels) >= 5 else f"{uid}: only {len(panels)} panels"

    return run


def run() -> None:
    trace, err_trace = _drive_demo()
    check("demo app returned trace ids", lambda: None if len(trace) == 32 else "no x-llmops-trace")
    check(
        "span row for /items/7 trace",
        rows_exist(
            "spans",
            f"trace_id='{trace}' AND service='{SERVICE}' AND kind='http_server' "
            "AND attrs->>'http.route'='/items/{item_id}'",
        ),
    )
    check(
        "child db span shares trace_id",
        rows_exist("spans", f"trace_id='{trace}' AND name='load_item' AND parent_id IS NOT NULL"),
    )
    check("log line shares trace_id (Loki)", _loki_line(trace))
    check(
        "5xx request: error span",
        rows_exist(
            "spans", f"trace_id='{err_trace}' AND status='error' AND attrs->>'http.status'='500'"
        ),
    )
    check(
        "metric via grafana: http_requests_total{demo}",
        _prom_via_grafana(f'http_requests_total{{service="{SERVICE}",route="/items/{{item_id}}"}}'),
    )
    check(
        "metric via grafana: 5xx counted",
        _prom_via_grafana(f'http_requests_total{{service="{SERVICE}",status_class="5xx"}}'),
    )
    check("grafana dashboards loaded", _dashboards_loaded)
    check("overview dashboard has panels", _dashboard_has_panels("llmops-overview"))
    check("backend dashboard has panels", _dashboard_has_panels("llmops-backend"))
