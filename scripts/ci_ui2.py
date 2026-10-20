"""U2 stack checks: demo traffic (including failures) through a real demo app, then the Overview
summary must match the database within 1%: requests, failed requests, Pulse minutes, AI calls
and AI cost."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase4 import _free_port
from ci_phase6 import FAKE_LLM_PORT
from ci_ui0 import psql

APP, ENV = "demo", "u2"  # its own environment, so earlier phases' traffic is not mixed in
TOLERANCE = 0.01  # 1 %
# path -> times: 60 ok, 12 failing (500), 20 AI calls, 4 failing AI calls (fake 429 -> 502), 4 slow
TRAFFIC = {
    "/items/{i}": 60,
    "/error": 12,
    "/llm?prompt=one two three": 20,
    "/llm?prompt=[429] one two": 4,
    "/slow": 4,
}


def _drive() -> int:
    port = _free_port()
    env = {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": ENV,
        "LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1",
    }
    cmd = [sys.executable, "-m", "uvicorn", "examples.demo_app.app:app", "--port", str(port)]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    sent = 0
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
        with httpx.Client(base_url=base, timeout=10) as c:
            for path, times in TRAFFIC.items():
                for i in range(times):
                    c.get(path.format(i=i))
                    sent += 1
        time.sleep(3)  # > SDK flush interval
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    print(f"  sent {sent} requests to the demo app (env={ENV})")
    return sent


def _db() -> dict[str, float]:
    span = f"FROM spans WHERE service='{APP}' AND env='{ENV}' AND kind='http_server'"
    llm = f"FROM llm_calls WHERE service='{APP}' AND env='{ENV}'"
    row = psql(
        f"SELECT (SELECT count(*) {span} AND attrs ? 'http.status'),"
        f" (SELECT count(*) {span} AND (attrs->>'http.status')::int >= 500),"
        f" (SELECT count(*) {llm}), (SELECT coalesce(sum(cost_usd), 0) {llm})"
    ).split("|")
    return dict(zip(("requests", "failed", "ai_calls", "ai_cost"), map(float, row), strict=True))


def _api() -> dict[str, float]:
    params = {"env": ENV, "range": "1h"}
    r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/summary", params=params, timeout=10)
    r.raise_for_status()
    s = r.json()
    req = s["requests_total"]
    ok = s["vitals"]["reliability"]["ok_ratio"]
    minutes = s["pulse"]["minutes"]
    return {
        "requests": req,
        "failed": round((1 - ok) * req) if ok is not None else 0,
        "ai_calls": s["vitals"]["ai_spend"]["calls"],
        "ai_cost": s["vitals"]["ai_spend"]["cost_usd"],
        "pulse_requests": sum(m["requests"] for m in minutes),
        "pulse_failed": sum(m["failed"] for m in minutes),
        "pulse_failing_minutes": s["pulse"]["summary"]["failing"],
    }


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE * max(abs(b), 1e-12)


def _matches(expected_requests: int):
    def run() -> str | None:
        db, api = _db(), _api()
        pairs = [
            ("requests", api["requests"], db["requests"]),
            ("failed requests", api["failed"], db["failed"]),
            ("Pulse requests", api["pulse_requests"], db["requests"]),
            ("Pulse failed", api["pulse_failed"], db["failed"]),
            ("AI calls", api["ai_calls"], db["ai_calls"]),
            ("AI cost (USD)", api["ai_cost"], db["ai_cost"]),
        ]
        bad = [f"{n}: screen={a:g} database={b:g}" for n, a, b in pairs if not _close(a, b)]
        if db["requests"] < expected_requests:
            bad.append(f"database has {db['requests']:g} of {expected_requests} requests so far")
        if not db["failed"] or not api["pulse_failing_minutes"]:
            bad.append("no failures recorded")
        if bad:
            return "; ".join(bad)
        for n, a, b in pairs:
            print(f"  {n:<16} screen={a:<12g} database={b:g}")
        print(f"  failing minutes on the Pulse: {api['pulse_failing_minutes']}")
        return None

    return run


def run() -> None:
    sent = _drive()
    check("U2: Overview numbers equal the database (1%)", _matches(sent))
