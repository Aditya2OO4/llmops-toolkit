"""U6 stack checks: two real eval runs of evals/ci/quality_u6.yaml (v1, then the deliberately worse
bad-v1). Quality must say "worse" with the size of the change the database gives, list the cases
that got worse, and QUAL-001 must appear in Needs attention."""

from __future__ import annotations

import time

import httpx
from ci_lib import SERVER, check
from ci_phase8 import _run_eval
from ci_ui0 import psql
from ci_ui3 import _once

APP = "quality-u6"
DATASET = "evals/ci/quality_u6.yaml"
WAIT_S = 90  # the CI server evaluates findings every 10 s


def _runs() -> str | None:
    for version in ("v1", "bad-v1"):
        proc = _run_eval(version, dataset=DATASET)
        print(proc.stdout[-1500:])
        if "run_id:" not in proc.stdout:
            return f"eval run {version} failed (exit {proc.returncode}): {proc.stderr[-400:]}"
    return None


def _db_means() -> dict[str, dict[str, float]]:
    """{version: {evaluator: mean 0-100}} of each version's latest run, straight from PostgreSQL."""
    out = psql(
        "SELECT r.prompt_version, s.evaluator, avg(s.value) FROM eval_scores s "
        "JOIN eval_runs r ON r.run_id = s.run_id "
        f"WHERE r.service = '{APP}' AND r.run_id IN (SELECT DISTINCT ON (prompt_version) run_id "
        f"FROM eval_runs WHERE service = '{APP}' ORDER BY prompt_version, started_at DESC) "
        "GROUP BY r.prompt_version, s.evaluator"
    )
    means: dict[str, dict[str, float]] = {}
    for line in out.splitlines():
        version, evaluator, mean = line.split("|")
        means.setdefault(version, {})[evaluator] = round(float(mean) * 100, 1)
    return means


def _compare() -> str | None:
    r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/quality/compare", timeout=10)
    if r.status_code != 200:
        return f"compare: HTTP {r.status_code} {r.text[:200]}"
    body = r.json()
    if (body["a"]["version"], body["b"]["version"]) != ("v1", "bad-v1"):
        return f"default comparison is {body['a']['version']} -> {body['b']['version']}"
    db = _db_means()
    bad = []
    for c in body["checks"]:
        want_a, want_b = db["v1"][c["evaluator"]], db["bad-v1"][c["evaluator"]]
        if abs(c["a"] - want_a) > 0.1 or abs(c["b"] - want_b) > 0.1:
            bad.append(f"{c['evaluator']}: screen {c['a']}->{c['b']}, db {want_a}->{want_b}")
        print(f"  {c['label']}: {c['a']} -> {c['b']} ({c['change']:+}) {c['verdict']}")
    cited = next((c for c in body["checks"] if c["evaluator"] == "citation_present"), None)
    if cited is None or cited["verdict"] != "worse":
        bad.append(f"'Cites its sources' is not worse: {cited}")
    elif abs(cited["change"] - round(cited["b"] - cited["a"], 1)) > 0.05:
        bad.append(f"change {cited['change']} is not after - before")
    if not body["worse_cases"]:
        bad.append("no case listed as worse")
    print(f"  cases that got worse: {len(body['worse_cases'])}")
    return "; ".join(bad) or None


def _qual_001() -> str | None:
    start = time.monotonic()
    while time.monotonic() - start < WAIT_S:
        r = httpx.get(f"{SERVER}/api/v1/apps/{APP}/insights", params={"env": "ci"}, timeout=10)
        found = [i for i in r.json()["items"] if i["rule_id"] == "QUAL-001"]
        if found:
            link = found[0]["evidence"]["links"][0]
            print(f"  QUAL-001 after {time.monotonic() - start:.0f} s: {found[0]['title']}")
            if link["query"] != {"a": "v1", "b": "bad-v1"}:
                return f"QUAL-001 links to {link['query']}"
            return None
        time.sleep(3)
    return f"no QUAL-001 for {APP} within {WAIT_S} s"


def run() -> None:
    check("U6 two eval runs (v1, then the worse bad-v1)", _once(_runs))
    check("U6 versions newest first", _versions)
    check("U6 compare: Worse with the database's size of change", _compare)
    check("U6 QUAL-001 in Needs attention, linking to the comparison", _once(_qual_001))


def _versions() -> str | None:
    items = httpx.get(f"{SERVER}/api/v1/apps/{APP}/quality/versions", timeout=10).json()["items"]
    got = [(v["version"], v["kind"], v["cases"]) for v in items[:2]]
    want = [("bad-v1", "test_run", 24), ("v1", "test_run", 24)]
    return None if got == want else f"versions {got}, expected {want}"
