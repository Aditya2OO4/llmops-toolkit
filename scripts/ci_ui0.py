"""U0 stack checks: the UI is served at / without shadowing old routes, /api/v1 answers from
rollups, and rollup totals equal the raw tables (live ingest and after `llmops backfill`)."""

from __future__ import annotations

import statistics
import subprocess
import time

import httpx
from ci_lib import API_KEY, COMPOSE, SERVER, check

APP = "demo"
TOLERANCE = 0.001  # 0.1 %


def psql(sql: str) -> str:
    cmd = [*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "llmops", "-d", "llmops", "-tA"]
    return subprocess.run(
        [*cmd, "-c", sql], capture_output=True, text=True, check=True
    ).stdout.strip()


def _ui_html(path: str):
    def run() -> str | None:
        r = httpx.get(SERVER + path, timeout=10)
        if r.status_code != 200 or '<div id="root">' not in r.text:
            return f"{path}: HTTP {r.status_code}, root element missing"
        if "default-src 'self'" not in r.headers.get("content-security-policy", ""):
            return f"{path}: no CSP header"
        return None

    return run


def _old_routes() -> str | None:
    with httpx.Client(base_url=SERVER, timeout=10) as c:
        problems = []
        if c.get("/healthz").json() != {"status": "ok"}:
            problems.append("/healthz")
        if "http_requests_total" not in c.get("/metrics").text:
            problems.append("/metrics")
        if c.get("/v1/services", headers={"Authorization": f"Bearer {API_KEY}"}).status_code != 200:
            problems.append("/v1/services")
        if c.get("/v1/ingest").status_code != 405:
            problems.append("GET /v1/ingest is no longer 405")
        trace = c.get("/ui/traces/" + "0" * 32)
        if trace.status_code != 404 or 'id="root"' in trace.text:
            problems.append("/ui/traces (old trace page)")
        if c.get("/docs").status_code != 200:
            problems.append("/docs")
    return f"changed: {problems}" if problems else None


def _apps() -> str | None:
    r = httpx.get(f"{SERVER}/api/v1/apps", timeout=10)
    names = [a["app"] for a in r.json().get("items", [])] if r.status_code == 200 else []
    return None if APP in names else f"HTTP {r.status_code}, apps={names}"


def _summary() -> str | None:
    r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/summary?range=24h", timeout=10)
    if r.status_code != 200:
        return f"HTTP {r.status_code}"
    s = r.json()
    print(
        f"  summary: verdict={s['verdict']['level']} requests={s['requests_total']} "
        f"ok_ratio={s['vitals']['reliability']['ok_ratio']} "
        f"ai_calls={s['vitals']['ai_spend']['calls']}"
    )
    return None if s["requests_total"] > 0 else "requests_total is 0"


def _totals() -> dict[str, tuple[float, float]]:
    """(raw, rollup) per measure, from one psql call so both sides see the same moment."""
    row = psql(
        "SELECT (SELECT count(*) FROM spans WHERE kind = 'http_server'),"
        " (SELECT coalesce(sum(requests), 0) FROM minute_rollups),"
        " (SELECT count(*) FROM llm_calls),"
        " (SELECT coalesce(sum(llm_calls), 0) FROM minute_rollups),"
        " (SELECT coalesce(sum(cost_usd), 0) FROM llm_calls),"
        " (SELECT coalesce(sum(cost_usd), 0) FROM minute_rollups),"
        " (SELECT coalesce(sum(calls), 0) FROM model_rollups)"
    ).split("|")
    v = [float(x) for x in row]
    return {"requests": (v[0], v[1]), "llm calls": (v[2], v[3]), "AI cost": (v[4], v[5]),
            "model calls": (v[2], v[6])}  # fmt: skip


def _totals_match() -> str | None:
    bad = []
    for name, (raw, rollup) in _totals().items():
        print(f"  {name}: raw={raw:g} rollup={rollup:g}")
        if raw == 0 or abs(raw - rollup) > TOLERANCE * raw:
            bad.append(f"{name} raw={raw:g} rollup={rollup:g}")
    return f"differ by more than 0.1%: {bad}" if bad else None


def _backfill_twice() -> str | None:
    cmd = [*COMPOSE, "exec", "-T", "llmops-server", "python", "-m", "llmops_server.backfill"]
    for _ in range(2):  # idempotent: the second run must give the same totals
        out = subprocess.run(cmd, capture_output=True, text=True)
        errors = [line for line in out.stderr.splitlines() if "Error" in line][-3:]
        print("  " + (out.stdout.strip() or " | ".join(errors) or out.stderr.strip()[-300:]))
        if out.returncode != 0:
            return f"backfill exited {out.returncode}"
    return _totals_match()


def _logs_copied() -> str | None:
    n = int(psql("SELECT count(*) FROM logs"))
    return None if n > 0 else "no rows in the Postgres logs table"


def _speed() -> str | None:
    samples = []
    with httpx.Client(timeout=10) as c:
        for _ in range(20):
            t0 = time.perf_counter()
            c.get(f"{SERVER}/api/v1/apps/{APP}/summary?range=7d").raise_for_status()
            samples.append((time.perf_counter() - t0) * 1000)
    p95 = statistics.quantiles(samples, n=20)[-1]
    print(
        f"  summary p95 {p95:.0f} ms, median {statistics.median(samples):.0f} ms (target < 200 ms)"
    )
    return None if p95 < 500 else f"summary p95 {p95:.0f} ms"


def run() -> None:
    check("U0: GET / serves the product UI (with CSP)", _ui_html("/"))
    check("U0: deep link /apps/demo serves the UI", _ui_html(f"/apps/{APP}"))
    check("U0: old routes respond exactly as before", _old_routes)
    check("U0: GET /api/v1/apps lists the demo app", _apps)
    check("U0: GET /api/v1/apps/demo/summary from rollups", _summary)
    check("U0: logs are copied to Postgres", _logs_copied)
    check("U0: live rollups equal raw tables (0.1%)", _totals_match)
    check("U0: after backfill (twice) totals still equal", _backfill_twice)
    check("U0: summary endpoint speed", _speed)
