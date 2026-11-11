"""G0 stack checks (docs/CI_GATES.md "Guard gates"): normal demo traffic gives no Guard finding;
a scripted burst against the real demo app gives one within 2 minutes; "Ignore this client"
resolves it and it stays quiet.

The demo app runs with the real SDK, so the visitor ids come from the real middleware. The server
runs with LLMOPS_INSIGHTS_INTERVAL_S=10 in CI (.env.ci).
"""

from __future__ import annotations

import json
import time

import httpx
from ci_lib import API_KEY, SERVER, check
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


def _beacon() -> str | None:
    """G1: guard.js is served and small; the beacon key takes interaction events only, as a browser
    sends them (text/plain, key in the URL); a wrong key and other event types are turned away."""
    js = httpx.get(f"{SERVER}/guard.js", timeout=10)
    if js.status_code != 200 or "javascript" not in js.headers.get("content-type", ""):
        return f"/guard.js: HTTP {js.status_code} {js.headers.get('content-type')}"
    if len(js.content) >= 5 * 1024:
        return f"guard.js is {len(js.content)} bytes, limit is 5120"
    print(f"  guard.js served, {len(js.content)} bytes")
    # Beacon reports are taken only for apps that sent events with the API key (review-1 F-016).
    queue = {
        "type": "queue",
        "service": APP,
        "env": ENV,
        "ts": time.time(),
        "queue": "q",
        "depth": 0,
    }
    auth = {"Authorization": f"Bearer {API_KEY}"}
    r = httpx.post(f"{SERVER}/v1/ingest", json=[queue], headers=auth, timeout=10)
    if r.status_code != 202 or r.json()["accepted"] != 1:
        return f"authenticated event for {APP}: HTTP {r.status_code} {r.text[:200]}"
    status = httpx.get(f"{SERVER}/api/v1/setup/status", timeout=10).json()
    key = status.get("beacon_key")
    if not key:
        return "setup status has no beacon_key"
    event = {
        "type": "interaction",
        "service": APP,
        "env": ENV,
        "ts": time.time(),
        "page": "/checkout",
        "input_mode": "mouse",
        "clicks": 3,
    }
    plain = {"content-type": "text/plain"}
    body = json.dumps([event])
    ok = httpx.post(f"{SERVER}/v1/ingest", params={"key": key}, content=body, headers=plain)
    if ok.status_code != 202 or ok.json()["accepted"] != 1:
        return f"beacon post: HTTP {ok.status_code} {ok.text[:200]}"
    bad = httpx.post(f"{SERVER}/v1/ingest", params={"key": "wrong"}, content=body, headers=plain)
    if bad.status_code != 401:
        return f"a wrong beacon key got HTTP {bad.status_code}, expected 401"
    other = {
        "type": "queue",
        "service": APP,
        "env": ENV,
        "ts": time.time(),
        "queue": "q",
        "depth": 1,
    }
    r = httpx.post(f"{SERVER}/v1/ingest", params={"key": key}, json=[other])
    if r.status_code != 202 or r.json()["accepted"] != 0:
        return f"the beacon key accepted a non-interaction event: {r.text[:200]}"
    time.sleep(2)  # the writer flushes in the background
    seen = httpx.get(f"{SERVER}/api/v1/setup/status", timeout=10).json()["interactions_total"]
    if seen < 1:
        return "the interaction event was accepted but is not stored"
    print(f"  beacon key took 1 interaction, refused a wrong key and a queue event ({seen} stored)")
    return None


def run() -> None:
    state: dict = {}
    check("guard: guard.js served, beacon key limited to interaction events", _once(_beacon))
    check("guard: normal demo traffic gives no finding", _once(_normal))
    check("guard: scripted burst gives GUARD-001 within 2 minutes", _once(_burst(state)))
    check("guard: Ignore this client resolves it and keeps it quiet", _once(_ignore(state)))
