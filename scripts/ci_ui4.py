"""U4 stack checks: requests through the real demo app (one AI call each), then
- Requests lists them (Recent, and Failed for a failing one),
- the request story's AI share equals the database (llm span time / request time) within 1%,
- its logs sit at the database offsets, and Details carries every raw span,
- the old server-rendered trace page still renders the same trace (shared loader)."""

from __future__ import annotations

import httpx
from ci_lib import SERVER, check
from ci_phase6 import FAKE_LLM_PORT
from ci_ui0 import psql
from ci_ui3 import DemoApp, _once

APP, ENV = "demo", "u4"
TOLERANCE = 0.01


def _api(path: str, **params) -> dict:
    r = httpx.get(f"{SERVER}/api/v1{path}", params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def _drive() -> str | None:
    llm = {"LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1"}
    with DemoApp(ENV, **llm) as app:
        for i in range(3):
            app.get("/llm", params={"prompt": f"story number {i}"})
        app.get("/error")
    print(f"  sent 3 AI requests and 1 failing request to the demo app (env={ENV})")
    return None


def _story() -> str | None:
    recent = _api(f"/apps/{APP}/requests", env=ENV, tab="recent", route="/llm")
    if recent["total"] < 3:
        return f"Requests lists {recent['total']} of 3 /llm requests"
    failed = _api(f"/apps/{APP}/requests", env=ENV, tab="failed")
    if not any(r["route"] == "/error" and r["status"] == 500 for r in failed["items"]):
        return "the failing /error request is not on the Failed tab"
    row = recent["items"][0]
    tid = row["trace_id"]
    s = _api(f"/requests/{tid}")
    where = f"FROM spans WHERE trace_id='{tid}'"
    root_ms, llm_ms = map(
        float,
        psql(
            f"SELECT (SELECT duration_ms {where} AND kind='http_server'),"
            f" (SELECT coalesce(sum(duration_ms), 0) {where} AND kind='llm')"
        ).split("|"),
    )
    want = llm_ms / root_ms
    got = s["headline"]["ai_share"]
    print(f"  story {tid}: {s['total_ms']:.0f} ms, AI share screen={got:.4f} database={want:.4f}")
    ai = s["ai"]
    print(f"  model={s['headline']['model']} calls={ai['calls']} cost=${ai['cost_usd']}")
    if abs(got - want) > TOLERANCE * max(want, 1e-9):
        return f"AI share {got} vs database {want}"
    if row["ai_calls"] != 1 or row["ai_cost_usd"] is None:
        return f"row shows {row['ai_calls']} AI calls, cost {row['ai_cost_usd']}"
    t0 = float(psql(f"SELECT extract(epoch FROM min(start_ts)) FROM spans WHERE trace_id='{tid}'"))
    db_logs = psql(
        f"SELECT extract(epoch FROM ts) FROM logs WHERE trace_id='{tid}' ORDER BY ts, id"
    )
    db_offsets = [round((float(x) - t0) * 1000) for x in db_logs.split()]
    offsets = [round(lg["offset_ms"]) for lg in s["logs"]]
    print(f"  log offsets (ms) screen={offsets} database={db_offsets}")
    if not offsets or offsets != db_offsets:
        return "log offsets differ from the database"
    n = int(psql(f"SELECT count(*) FROM spans WHERE trace_id='{tid}'"))
    if len(s["raw"]["spans"]) != n:
        return f"Details has {len(s['raw']['spans'])} of {n} spans"
    labels = [st["label"] for st in s["steps"]]
    print(f"  steps: {labels}")
    if "Asked the AI model" not in labels:
        return "no AI step in the story"
    page = httpx.get(f"{SERVER}/ui/traces/{tid}", timeout=10)
    if page.status_code != 200 or tid not in page.text:
        return f"old trace page: HTTP {page.status_code}"
    return None


def run() -> None:
    check("U4: demo traffic for request stories", _once(_drive))
    check("U4: story equals the database (AI share 1%, logs)", _story)
