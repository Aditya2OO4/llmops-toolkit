"""U7 stack checks: the Advanced page's component health matches the stack mode.

core: the database works, Prometheus / Loki / Grafana are "not_running", there is no Grafana
link, and logs still reach PostgreSQL (the product UI does not need Loki).
advanced: every component is "ok" and the Grafana link is offered."""

from __future__ import annotations

import time

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase6 import FAKE_LLM_PORT
from ci_ui0 import psql
from ci_ui3 import DemoApp, _once

TOOLS = ("loki", "prometheus", "grafana")


def _advanced() -> dict:
    r = httpx.get(f"{SERVER}/api/v1/advanced", timeout=15)
    r.raise_for_status()
    return r.json()


def _health(mode: str):
    def check_fn() -> str | None:
        body = _advanced()
        states = {c["name"]: c["state"] for c in body["components"]}
        print(f"  {mode}: {states}; links {[link['kind'] for link in body['links']]}")
        want_tool = "not_running" if mode == "core" else "ok"
        bad = [f"database {states.get('database')}"] if states.get("database") != "ok" else []
        bad += [f"{t} {states.get(t)}" for t in TOOLS if states.get(t) != want_tool]
        has_grafana = any(link["kind"] == "grafana" for link in body["links"])
        if has_grafana != (mode == "advanced"):
            bad.append(f"Grafana link offered: {has_grafana}")
        return "; ".join(bad) or None

    return check_fn


def _logs_without_loki() -> str | None:
    marker = "u7 core mode log line"
    event = {
        "type": "log",
        "service": "u7",
        "env": "ci",
        "ts": time.time(),
        "level": "INFO",
        "msg": marker,
    }
    r = httpx.post(
        f"{SERVER}/v1/ingest",
        json=[event],
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=10,
    )
    if r.status_code != 202:
        return f"ingest: HTTP {r.status_code} {r.text[:200]}"
    time.sleep(2)  # the writer flushes in the background
    n = int(psql(f"SELECT count(*) FROM logs WHERE msg = '{marker}'"))
    return None if n >= 1 else "log line not in PostgreSQL"


def _seed() -> str | None:
    """Core mode skips the backend phases that send demo traffic; send a small mix here."""
    llm = {"LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1"}
    paths = ["/items/1"] * 10 + ["/llm?prompt=core mode"] * 5 + ["/error"] * 3 + ["/checkout"] * 2
    with DemoApp("ci", **llm) as app:
        for path in paths:
            app.get(path)
    print(f"  sent {len(paths)} demo requests (env ci)")
    return None


def seed() -> None:
    check("U7 core: demo traffic for the UI checks", _once(_seed))


def run(mode: str) -> None:
    check(f"U7 Advanced page health matches the {mode} stack", _health(mode))
    check("U7 logs reach PostgreSQL (the UI does not need Loki)", _logs_without_loki)
