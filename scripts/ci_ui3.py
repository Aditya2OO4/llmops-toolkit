"""U3 stack checks: failures induced through the real demo app make ERR-001 appear on the
Needs attention API within 2 minutes; after recovery it resolves by itself.

The route needs a usual value to compare with, so normal history for it (2-3 hours old) is sent
straight to /v1/ingest first. The server runs with LLMOPS_INSIGHTS_INTERVAL_S=10 and
LLMOPS_INSIGHTS_RESOLVE_AFTER_S=30 in CI (.env.ci); the defaults are 60 s and 10 minutes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase4 import _free_port

APP, ENV, ROUTE = "demo", "u3", "/checkout"  # own environment: earlier phases do not mix in
APPEAR_S, RESOLVE_S = 120.0, 180.0
FAILED, OK_DURING = 25, 25  # 50% failing while broken
OK_AFTER = 1500  # 25 of 1,550 = 1.6%: below the 2% floor, so the route has recovered


def _history() -> None:
    now = time.time()
    events = []
    for i in range(40):  # one normal request every 90 s, 3 to 2 hours ago
        n = int(now) * 100 + i
        events.append(
            {
                "type": "span",
                "service": APP,
                "env": ENV,
                "trace_id": f"{n:032x}",
                "span_id": f"{n:016x}",
                "parent_id": None,
                "name": f"GET {ROUTE}",
                "kind": "http_server",
                "start_ts": now - 3 * 3600 + i * 90,
                "duration_ms": 12.0,
                "status": "ok",
                "attrs": {"http.route": ROUTE, "http.method": "GET", "http.status": 200},
            }
        )
    headers = {"Authorization": f"Bearer {API_KEY}"}
    r = httpx.post(f"{SERVER}/v1/ingest", json=events, headers=headers, timeout=10)
    assert r.status_code == 202 and r.json()["accepted"] == 40, r.text
    print(f"  sent 40 normal {ROUTE} requests from 2-3 hours ago as history (env={ENV})")


class DemoApp:
    """The real demo app as a process, sending to the stack under its own environment."""

    def __init__(self, env: str = ENV, **extra: str) -> None:
        self.env, self.extra = env, extra

    def __enter__(self) -> httpx.Client:
        port = _free_port()
        env = {**os.environ, "LLMOPS_URL": SERVER, "LLMOPS_API_KEY": API_KEY}
        env |= {"LLMOPS_ENV": self.env, **self.extra}
        cmd = [sys.executable, "-m", "uvicorn", "examples.demo_app.app:app", "--port", str(port)]
        self.proc = subprocess.Popen(
            cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if self.client.get("/healthz", timeout=2).status_code == 200:
                    return self.client
            except httpx.HTTPError:
                time.sleep(0.5)
        raise AssertionError("demo app did not start")

    def __exit__(self, *exc) -> None:
        time.sleep(3)  # > SDK flush interval
        self.client.close()
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def _findings(status: str) -> list[dict]:
    params = {"env": ENV, "status": status, "limit": 100}
    r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/insights", params=params, timeout=10)
    r.raise_for_status()
    return [i for i in r.json()["items"] if i["rule_id"] == "ERR-001" and ROUTE in i["title"]]


def _wait(status: str, limit_s: float) -> tuple[dict, float]:
    start = time.monotonic()
    while time.monotonic() - start < limit_s:
        found = _findings(status)
        if found:
            return found[0], time.monotonic() - start
        time.sleep(2)
    raise AssertionError(f"no {status} ERR-001 for {ROUTE} after {limit_s:.0f} s")


def _appears(state: dict):
    def run() -> str | None:
        _history()
        with DemoApp() as app:
            for i in range(FAILED):
                app.get("/checkout", params={"order": i, "fail": "true"})
                app.get("/checkout", params={"order": i})
        print(f"  sent {FAILED} failing and {OK_DURING} working {ROUTE} requests")
        finding, took = _wait("open", APPEAR_S)
        state["id"] = finding["id"]
        print(f"  ERR-001 appeared after {took:.0f} s (limit {APPEAR_S:.0f} s): {finding['title']}")
        print(f"  how we decided: {finding['how_decided']}")
        summary = httpx.get(f"{SERVER}/api/v1/apps/{APP}/summary", params={"env": ENV}).json()
        print(f"  Overview verdict: {summary['verdict']['level']}")
        if summary["verdict"]["level"] != "critical":
            return f"verdict is {summary['verdict']['level']}, expected critical (50% failing)"
        others = {i["rule_id"] for i in summary["insights"]} - {"ERR-001"}
        print(f"  other findings for this app: {sorted(others) or 'none'}")
        return None

    return run


def _resolves(state: dict):
    def run() -> str | None:
        with DemoApp() as app:
            for i in range(OK_AFTER):
                app.get("/checkout", params={"order": i})
        print(f"  recovered: sent {OK_AFTER} working {ROUTE} requests")
        finding, took = _wait("resolved", RESOLVE_S)
        if finding["id"] != state.get("id"):
            return f"resolved {finding['id']}, but the open one was {state.get('id')}"
        print(f"  ERR-001 resolved by itself after {took:.0f} s (limit {RESOLVE_S:.0f} s)")
        if _findings("open"):
            return "ERR-001 is still listed as open"
        return None

    return run


def _once(fn):
    """check() retries; these steps send traffic and wait themselves, so they run exactly once."""
    done: list[str | None] = []

    def run() -> str | None:
        if not done:
            try:
                done.append(fn())
            except Exception as exc:  # noqa: BLE001
                done.append(f"{type(exc).__name__}: {exc}")
        return done[0]

    return run


def run() -> None:
    state: dict = {}
    check("U3: failures via demo app -> ERR-001 in 2 min", _once(_appears(state)))
    check("U3: after recovery ERR-001 resolves by itself", _once(_resolves(state)))
