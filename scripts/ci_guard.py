"""G0 stack checks (docs/CI_GATES.md "Guard gates"): normal demo traffic gives no Guard finding;
a scripted burst against the real demo app gives one within 2 minutes; "Ignore this client"
resolves it and it stays quiet.

The demo app runs with the real SDK, so the visitor ids come from the real middleware. The server
runs with LLMOPS_INSIGHTS_INTERVAL_S=10 in CI (.env.ci).
"""

from __future__ import annotations

import time

import httpx
from ci_lib import SERVER, check
from ci_ui3 import DemoApp, _once

APP, ENV, ROUTE = "demo", "guard", "/checkout"
PERSON = {"user-agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/130.0"}
SCRIPT = {"user-agent": "python-requests/2.31"}
NORMAL, BURST = 10, 400  # 2 a minute for a person; 80 a minute for the script
APPEAR_S, QUIET_S = 120.0, 30.0


def _guard(status: str = "open") -> list[dict]:
    params = {"env": ENV, "status": status, "limit": 100}
    r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/insights", params=params, timeout=10)
    r.raise_for_status()
    return [i for i in r.json()["items"] if i["rule_id"].startswith("GUARD-")]


def _normal() -> str | None:
    with DemoApp(env=ENV) as app:
        for i in range(NORMAL):
            app.get(ROUTE, params={"order": i}, headers=PERSON)
    print(f"  sent {NORMAL} normal requests from one browser-like visitor (env={ENV})")
    time.sleep(QUIET_S)  # three evaluator rounds
    found = _guard()
    if found:
        return f"normal traffic produced {[i['title'] for i in found]}"
    print("  no Guard finding for normal traffic")
    return None


def _burst(state: dict):
    def run() -> str | None:
        with DemoApp(env=ENV) as app:
            for i in range(BURST):
                app.get(ROUTE, params={"order": i}, headers=SCRIPT)
        print(f"  sent a scripted burst of {BURST} requests")
        start = time.monotonic()
        while time.monotonic() - start < APPEAR_S:
            found = [i for i in _guard() if i["rule_id"] == "GUARD-001"]
            if found:
                state["finding"] = found[0]
                took = time.monotonic() - start
                print(f"  GUARD-001 appeared after {took:.0f} s (limit {APPEAR_S:.0f} s)")
                print(f"  {found[0]['title']}: {found[0]['how_decided']}")
                return None
            time.sleep(2)
        return f"no GUARD-001 within {APPEAR_S:.0f} s"

    return run


def _ignore(state: dict):
    def run() -> str | None:
        finding = state["finding"]
        client = next(link["query"]["client"] for link in finding["evidence"]["links"])
        url = f"{SERVER}/api/v1/apps/{APP}/guard/ignored"
        r = httpx.post(url, params={"env": ENV}, json={"client": client}, timeout=10)
        if r.status_code != 200 or r.json()["resolved"] < 1:
            return f"ignore: HTTP {r.status_code} {r.text[:200]}"
        if _guard():
            return "the finding is still open right after Ignore this client"
        time.sleep(QUIET_S)
        if _guard():
            return "the finding came back after Ignore this client"
        print(f"  ignored {client}: finding resolved and no new one in {QUIET_S:.0f} s")
        return None

    return run


def run() -> None:
    state: dict = {}
    check("guard: normal demo traffic gives no finding", _once(_normal))
    check("guard: scripted burst gives GUARD-001 within 2 minutes", _once(_burst(state)))
    check("guard: Ignore this client resolves it and keeps it quiet", _once(_ignore(state)))
