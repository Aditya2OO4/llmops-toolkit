"""Phase 7 checks: the trace page for a real demo request shows its spans, logs and LLM call,
and Grafana links (Loki derived field, trace_id table columns) point at that page."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable

import httpx
from ci_lib import API_KEY, GRAFANA, GRAFANA_AUTH, SERVER, check
from ci_phase4 import _free_port
from ci_phase6 import FAKE_LLM_PORT, PROMPT


def _demo_llm_trace() -> str:
    """Run the demo API, make one /llm call, return its trace id."""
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
        r = httpx.get(f"{base}/llm", params={"prompt": PROMPT}, timeout=20)
        r.raise_for_status()
        time.sleep(2.5)  # SDK flush interval
        return r.headers.get("x-llmops-trace", "").split("-")[0]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _page_has(trace: str) -> Callable[[], str | None]:
    """Spans, logs and the LLM call of the trace all appear in the HTML."""

    def run() -> str | None:
        r = httpx.get(f"{SERVER}/ui/traces/{trace}", timeout=10)
        if r.status_code != 200:
            return f"HTTP {r.status_code}"
        html = r.text
        problems = []
        if html.count("data-span=") < 3:  # http_server + llm + http_client
            problems.append(f"{html.count('data-span=')} spans")
        for text in ("GET /llm", "llm fake/fake-model", "POST 127.0.0.1"):
            if text not in html:
                problems.append(f"missing span '{text}'")
        if "data-llm-call=" not in html or "3 / 5" not in html:
            problems.append("LLM call row (3 / 5 tokens) missing")
        if "data-log" not in html or "calling the LLM" not in html:
            problems.append("log line missing")
        return "; ".join(problems) or None

    return run


def _status(path: str, expected: int) -> Callable[[], str | None]:
    def run() -> str | None:
        got = httpx.get(f"{SERVER}{path}", timeout=10).status_code
        return None if got == expected else f"expected {expected}, got {got}"

    return run


def _loki_derived_field_opens_page(trace: str) -> Callable[[], str | None]:
    def run() -> str | None:
        ds = httpx.get(f"{GRAFANA}/api/datasources/uid/loki", auth=GRAFANA_AUTH, timeout=10).json()
        fields = ds.get("jsonData", {}).get("derivedFields", [])
        field = next((f for f in fields if f.get("name") == "trace_id"), None)
        if not field:
            return "Loki datasource has no trace_id derived field"
        line = json.dumps({"trace_id": trace, "span_id": None}, separators=(",", ":"))
        match = re.search(field["matcherRegex"], line)
        if not match or match.group(1) != trace:
            return f"matcherRegex {field['matcherRegex']!r} does not extract the trace id"
        url = field["url"].replace("${__value.raw}", trace)
        got = httpx.get(url, timeout=10).status_code
        return None if got == 200 else f"derived link {url} -> HTTP {got}"

    return run


def _dashboard_links(uid: str, panel_title: str) -> Callable[[], str | None]:
    def run() -> str | None:
        r = httpx.get(f"{GRAFANA}/api/dashboards/uid/{uid}", auth=GRAFANA_AUTH, timeout=10)
        dash = r.json().get("dashboard", {})
        panel = next((p for p in dash.get("panels", []) if p.get("title") == panel_title), None)
        if panel is None:
            return f"{uid}: no panel '{panel_title}'"
        urls = [
            link["url"]
            for o in panel["fieldConfig"]["overrides"]
            for prop in o["properties"]
            if prop["id"] == "links"
            for link in prop["value"]
        ]
        return None if any("/ui/traces/${__value.raw}" in u for u in urls) else "no trace link"

    return run


def run() -> None:
    trace = _demo_llm_trace()
    check("demo /llm returned a trace id", lambda: None if len(trace) == 32 else "no trace id")
    check("trace page shows spans + logs + LLM call", _page_has(trace))
    check("trace page 404 for unknown trace", _status(f"/ui/traces/{'0' * 32}", 404))
    check("trace page 400 for invalid id", _status("/ui/traces/not-a-trace", 400))
    check("grafana loki log line links to trace page", _loki_derived_field_opens_page(trace))
    check(
        "grafana traces dashboard: slow requests link",
        _dashboard_links("llmops-traces", "Slowest requests"),
    )
    check(
        "grafana LLM dashboard: recent calls link",
        _dashboard_links("llmops-llm", "Recent LLM calls"),
    )
