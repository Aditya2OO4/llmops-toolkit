"""Phase 6 checks: the demo app calls the fake local LLM (no real keys) and tokens, cost,
latency, TTFT (streaming) and error types (429 -> rate_limit, timeout, bad_json) all land.

TTFT lands in PostgreSQL `llm_calls.ttft_ms` (the frozen metrics contract has no TTFT metric);
everything else is checked in Prometheus (queried through Grafana) and in Postgres.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from ci_lib import API_KEY, GRAFANA, GRAFANA_AUTH, SERVER, check
from ci_phase1 import service_healthy
from ci_phase4 import SERVICE, _free_port, _prom_via_grafana
from ci_phase5 import sql_at_least

FAKE_LLM_PORT = os.getenv("LLMOPS_FAKE_LLM_PORT", "8089")
# fake/fake-model costs $1 / 1M input and $2 / 1M output tokens (llmops_toolkit/data/prices.json)
PROMPT = "one two three"  # 3 input tokens; the fake reply is always 5 output tokens
EXPECTED_COST = 3 * 1e-6 + 5 * 2e-6


def _drive_demo() -> dict[str, str]:
    """Run the demo API, call /llm in every mode, return {mode: trace_id}."""
    port = _free_port()
    env = {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": "ci",
        "LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1",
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
        traces: dict[str, str] = {}
        calls = {
            "ok": {"prompt": PROMPT},
            "ok2": {"prompt": PROMPT},
            "stream": {"prompt": PROMPT, "stream": "true"},
            "stream2": {"prompt": PROMPT, "stream": "true"},
            "rate_limit": {"prompt": "[429] hello"},
            "timeout": {"prompt": "[timeout] hello"},
            "bad_json": {"prompt": "[badjson] hello"},
        }
        for mode, params in calls.items():
            r = httpx.get(f"{base}/llm", params=params, timeout=20)
            expected = 200 if mode in ("ok", "ok2", "stream", "stream2") else 502
            assert r.status_code == expected, f"{mode}: HTTP {r.status_code} {r.text[:100]}"
            traces[mode] = r.headers.get("x-llmops-trace", "").split("-")[0]
        time.sleep(2.5)  # SDK flush interval
        return traces
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _cost_matches(trace: str):
    def run() -> str | None:
        from ci_phase2 import psql_count

        lo, hi = EXPECTED_COST * 0.999, EXPECTED_COST * 1.001
        n = psql_count(
            f"SELECT count(*) FROM llm_calls WHERE trace_id='{trace}' AND input_tokens=3 "
            f"AND output_tokens=5 AND cost_usd BETWEEN {lo} AND {hi}"
        )
        return None if n == 1 else f"no llm_calls row with 3/5 tokens and cost {EXPECTED_COST}"

    return run


def _grafana_pg_query_works() -> str | None:
    dash = json.loads(Path("docker/grafana/dashboards/llm.json").read_text(encoding="utf-8"))
    panel = next(p for p in dash["panels"] if p["title"].startswith("Time to first token"))
    sql = panel["targets"][0]["rawSql"].replace("$service", SERVICE).replace("$env", "ci")
    body = {
        "from": "now-1h",
        "to": "now",
        "queries": [
            {
                "refId": "A",
                "datasource": panel["targets"][0]["datasource"],
                "rawSql": sql,
                "format": "time_series",
                "rawQuery": True,
                "intervalMs": 60000,
                "maxDataPoints": 100,
            }
        ],
    }
    r = httpx.post(f"{GRAFANA}/api/ds/query", json=body, auth=GRAFANA_AUTH, timeout=15)
    result = r.json().get("results", {}).get("A", {})
    if r.status_code != 200 or result.get("error"):
        return f"HTTP {r.status_code}: {result.get('error') or r.text[:200]}"
    frames = result.get("frames", [])
    return (
        None if frames and frames[0]["data"]["values"][0] else "TTFT panel query returned no rows"
    )


def run() -> None:
    check("fake-llm healthy", service_healthy("fake-llm"))
    traces = _drive_demo()
    llm = f"FROM llm_calls WHERE service='{SERVICE}' AND provider='fake'"
    check(
        "llm_calls: tokens, cost, latency recorded",
        sql_at_least(
            f"SELECT count(*) {llm} AND error IS NULL AND input_tokens > 0 AND output_tokens > 0 "
            "AND cost_usd > 0 AND latency_ms > 0",
            4,
        ),
    )
    check("llm cost = tokens x price table", _cost_matches(traces["ok"]))
    check(
        "streaming: ttft_ms recorded, ttft < latency",
        sql_at_least(
            f"SELECT count(*) {llm} AND streaming AND error IS NULL AND ttft_ms >= 150 "
            "AND ttft_ms < latency_ms AND output_tokens = 5",
            2,
        ),
    )
    check(
        "non-streaming rows have no ttft",
        sql_at_least(f"SELECT count(*) {llm} AND NOT streaming AND ttft_ms IS NULL", 2),
    )
    for err, mode in (
        ("rate_limit", "rate_limit"),
        ("timeout", "timeout"),
        ("bad_json", "bad_json"),
    ):
        check(
            f"llm error '{err}' recorded + error span",
            sql_at_least(
                f"SELECT count(*) FROM llm_calls l JOIN spans s ON s.span_id = l.span_id "
                f"AND s.trace_id = l.trace_id WHERE l.trace_id='{traces[mode]}' "
                f"AND l.error='{err}' "
                "AND s.kind='llm' AND s.status='error'"
            ),
        )
    check(
        "llm span is child of the http span",
        sql_at_least(
            "SELECT count(*) FROM spans c JOIN spans h ON c.parent_id = h.span_id "
            f"AND c.trace_id = h.trace_id WHERE c.trace_id='{traces['ok']}' AND c.kind='llm' "
            "AND h.kind='http_server'"
        ),
    )
    svc = f'service="{SERVICE}",provider="fake"'
    check(
        "metric llm_tokens_total input",
        _prom_via_grafana(f'llm_tokens_total{{{svc},direction="input"}}'),
    )
    check(
        "metric llm_tokens_total output",
        _prom_via_grafana(f'llm_tokens_total{{{svc},direction="output"}}'),
    )
    check("metric llm_cost_usd_total", _prom_via_grafana(f"llm_cost_usd_total{{{svc}}} > 0"))
    check("metric llm_latency_seconds", _prom_via_grafana(f"llm_latency_seconds_count{{{svc}}}"))
    check(
        "metric llm_requests_total error",
        _prom_via_grafana(f'llm_requests_total{{{svc},status="error"}}'),
    )
    for err in ("rate_limit", "timeout", "bad_json"):
        check(
            f"metric llm_errors_total {err}",
            _prom_via_grafana(f'llm_errors_total{{{svc},error_type="{err}"}}'),
        )
    check("grafana LLM dashboard loaded", _llm_dashboard_loaded)
    check("grafana postgres TTFT panel query returns rows", _grafana_pg_query_works)


def _llm_dashboard_loaded() -> str | None:
    r = httpx.get(f"{GRAFANA}/api/dashboards/uid/llmops-llm", auth=GRAFANA_AUTH, timeout=10)
    n = len(r.json().get("dashboard", {}).get("panels", []))
    return None if n >= 10 else f"LLM dashboard has {n} panels"
