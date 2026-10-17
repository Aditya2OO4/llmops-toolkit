"""Phase 10 checks: the Evals dashboard.

Phases 8/9 already ran the demo dataset with prompt versions v1 and bad-v1. Here:
Prometheus returns both prompt_version series, Grafana has loaded the dashboard, every panel
query executes through Grafana (template variables substituted), and the Postgres panels show
the bad-v1 regression and the failed cases.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from ci_lib import GRAFANA, GRAFANA_AUTH, check
from ci_phase4 import SERVICE

DASHBOARD = Path("docker/grafana/dashboards/evals.json")
UID = "llmops-evals"
VERSIONS = ("v1", "bad-v1")
VARS = {"$service": SERVICE, "$env": "ci", "$threshold": "0.05"}
MUST_HAVE_ROWS = (
    "Score per evaluator and prompt_version",
    "Score trend per run (offline)",
    "Regressions vs previous run",
    "Worst cases (failed scores)",
    "Runs",
)


def _subst(text: str) -> str:
    for key, value in VARS.items():
        text = text.replace(key, value)
    return text


def _query(t: dict[str, Any]) -> dict[str, Any]:
    q: dict[str, Any] = {
        "refId": "A",
        "datasource": t["datasource"],
        "intervalMs": 15000,
        "maxDataPoints": 200,
    }
    if "rawSql" in t:
        q.update(rawSql=_subst(t["rawSql"]), format=t["format"], rawQuery=True)
    else:
        q.update(expr=_subst(t["expr"]), range=True, instant=False)
    body = {"from": "now-1h", "to": "now", "queries": [q]}
    r = httpx.post(f"{GRAFANA}/api/ds/query", json=body, auth=GRAFANA_AUTH, timeout=20)
    result = r.json().get("results", {}).get("A", {})
    if r.status_code != 200 or result.get("error"):
        raise AssertionError(f"HTTP {r.status_code}: {result.get('error') or r.text[:300]}")
    return result


def _rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Table frames as a list of {column: value} rows (all frames)."""
    rows = []
    for frame in result.get("frames", []):
        names = [f["name"] for f in frame["schema"]["fields"]]
        values = frame["data"]["values"]
        rows += [dict(zip(names, col, strict=True)) for col in zip(*values, strict=True)]
    return rows


def _panels() -> dict[str, dict[str, Any]]:
    dash = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    return {p["title"]: p for p in dash["panels"] if p.get("targets")}


def _both_series() -> str | None:
    expr = (
        f'count by (prompt_version) (llmops_eval_score{{service="{SERVICE}",env="ci",'
        f'mode="offline",prompt_version=~"{"|".join(VERSIONS)}"}})'
    )
    r = httpx.get(
        f"{GRAFANA}/api/datasources/proxy/uid/prometheus/api/v1/query",
        params={"query": expr},
        auth=GRAFANA_AUTH,
        timeout=10,
    )
    found = {s["metric"].get("prompt_version") for s in r.json().get("data", {}).get("result", [])}
    missing = set(VERSIONS) - found
    return f"prompt_version series missing: {sorted(missing)}" if missing else None


def _loaded() -> str | None:
    r = httpx.get(f"{GRAFANA}/api/dashboards/uid/{UID}", auth=GRAFANA_AUTH, timeout=10)
    if r.status_code != 200:
        return f"HTTP {r.status_code}"
    dash = r.json().get("dashboard", {})
    if dash.get("title") != "LLMOps / Evals":
        return f"unexpected title {dash.get('title')!r}"
    n = len(dash.get("panels", []))
    return None if n >= 8 else f"only {n} panels"


def _all_panels_query() -> str | None:
    empty = []
    for title, p in _panels().items():
        try:
            result = _query(p["targets"][0])
        except AssertionError as exc:
            return f"panel '{title}': {exc}"
        if title in MUST_HAVE_ROWS and not any(
            f["data"]["values"] and f["data"]["values"][0] for f in result.get("frames", [])
        ):
            empty.append(title)
    return f"panels without data: {empty}" if empty else None


def _regression_row() -> str | None:
    rows = _rows(_query(_panels()["Regressions vs previous run"]["targets"][0]))
    hit = [
        r
        for r in rows
        if r.get("evaluator") == "faithfulness"
        and r.get("prompt_version") == "bad-v1"
        and r.get("baseline_version") == "v1"
        and (r.get("delta") or 0) < -0.05
    ]
    return None if hit else f"no faithfulness v1 -> bad-v1 regression row in {rows[:5]}"


def _worst_cases_link_traces() -> str | None:
    rows = _rows(_query(_panels()["Worst cases (failed scores)"]["targets"][0]))
    linked = [r for r in rows if r.get("prompt_version") == "bad-v1" and r.get("trace_id")]
    return None if linked else "no failed bad-v1 cases with a trace_id"


def run() -> None:
    check("prometheus: eval series for v1 and bad-v1", _both_series)
    check("grafana evals dashboard loaded", _loaded)
    check("evals dashboard: every panel query runs", _all_panels_query)
    check("evals dashboard: regression v1 -> bad-v1 row", _regression_row)
    check("evals dashboard: worst cases with trace_id", _worst_cases_link_traces)
