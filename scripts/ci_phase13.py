"""Phase 13 checks: two independent, differently named services on the SAME running stack.

- `jobboard` (examples/jobboard: FastAPI + SQLite + LLM) and `research-agent`
  (examples/research_agent: plain asyncio script, no web framework) are configured only through
  LLMOPS_* env vars.
- Both appear in GET /v1/services and in Prometheus with distinct `service` labels (and in the
  Grafana service dropdown), while the ingest server was not restarted: no infra change.
- With LLMOPS_PROPAGATE_HOSTS the agent's call into jobboard continues the agent's trace.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

import httpx
from ci_lib import API_KEY, GRAFANA, GRAFANA_AUTH, SERVER, check
from ci_phase4 import _free_port, _prom_via_grafana
from ci_phase5 import sql_at_least
from ci_phase6 import FAKE_LLM_PORT

SERVICES = ("jobboard", "research-agent")
TOPICS = ("python", "rag", "sql")


def _env(service: str, **extra: str) -> dict[str, str]:
    return {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": "ci",
        "LLMOPS_SERVICE": service,
        "LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1",
        **extra,
    }


def _services() -> dict:
    r = httpx.get(
        f"{SERVER}/v1/services", headers={"Authorization": f"Bearer {API_KEY}"}, timeout=5
    )
    r.raise_for_status()
    return r.json()


def _run_both() -> tuple[list[str], str]:
    """Start jobboard, drive it directly and through the agent; return (agent traces, output)."""
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    app = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "examples.jobboard.app:app", "--port", str(port)],
        env=_env("jobboard"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base}/healthz", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise AssertionError("jobboard did not start")
        httpx.get(f"{base}/jobs/99", timeout=5)  # a 404
        httpx.post(f"{base}/match", json={"resume": "python rag"}, timeout=10).raise_for_status()
        agent = subprocess.run(
            [sys.executable, "-m", "examples.research_agent.agent", *TOPICS],
            env=_env(
                "research-agent", JOBBOARD_URL=base, LLMOPS_PROPAGATE_HOSTS=f"127.0.0.1:{port}"
            ),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if agent.returncode != 0:
            raise AssertionError(f"agent exit {agent.returncode}: {agent.stderr[-500:]}")
        time.sleep(2.5)  # > SDK flush interval, before jobboard stops
        return re.findall(r"^trace: ([0-9a-f]{32})$", agent.stdout, re.M), agent.stdout
    finally:
        app.terminate()
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            app.kill()


def run() -> None:
    since = _services()["since"]
    traces, out = _run_both()
    print(out)
    check(f"agent ran {len(TOPICS)} traced topics", lambda: None if len(traces) == 3 else out)

    def both_listed() -> str | None:
        data = _services()
        if data["since"] != since:
            return "ingest server restarted between the services (infra changed)"
        names = {(r["service"], r["env"]) for r in data["services"]}
        missing = [s for s in SERVICES if (s, "ci") not in names]
        return f"not in /v1/services: {missing}" if missing else None

    check("both services in /v1/services, same server", both_listed)
    check(
        "prometheus: jobboard http_requests_total",
        _prom_via_grafana(
            'http_requests_total{service="jobboard",env="ci",route="/jobs/{job_id}"}'
        ),
    )
    for service in SERVICES:
        check(
            f"prometheus: {service} llm_requests_total",
            _prom_via_grafana(f'llm_requests_total{{service="{service}",env="ci"}}'),
        )

    def distinct_labels() -> str | None:
        r = httpx.get(
            f"{GRAFANA}/api/datasources/proxy/uid/prometheus/api/v1/query",
            params={"query": 'count by (service) (llm_requests_total{env="ci"})'},
            auth=GRAFANA_AUTH,
            timeout=10,
        )
        found = {s["metric"]["service"] for s in r.json()["data"]["result"]}
        return None if set(SERVICES) <= found else f"service labels: {sorted(found)}"

    check("distinct service labels in prometheus", distinct_labels)

    def in_dropdown() -> str | None:
        r = httpx.get(
            f"{GRAFANA}/api/datasources/proxy/uid/prometheus/api/v1/label/service/values",
            auth=GRAFANA_AUTH,
            timeout=10,
        )
        values = set(r.json().get("data", []))
        return None if set(SERVICES) <= values else f"service values: {sorted(values)}"

    check("both in Grafana's service dropdown", in_dropdown)
    ids = ",".join(f"'{t}'" for t in traces) or "''"
    check(
        "one trace spans both services (propagation)",
        sql_at_least(
            "SELECT count(*) FROM (SELECT trace_id FROM spans WHERE trace_id IN "
            f"({ids}) GROUP BY trace_id HAVING count(DISTINCT service) = 2) t",
            len(TOPICS),
        ),
    )
    check(
        "jobboard server span is child of the agent's client span",
        sql_at_least(
            "SELECT count(*) FROM spans s JOIN spans c ON c.span_id = s.parent_id "
            "AND c.trace_id = s.trace_id WHERE s.service = 'jobboard' AND s.kind = 'http_server' "
            "AND c.service = 'research-agent' AND c.kind = 'http_client' "
            f"AND s.trace_id IN ({ids})",
            2 * len(TOPICS),  # GET /jobs and GET /jobs/{id} per topic (every topic has a match)
        ),
    )
