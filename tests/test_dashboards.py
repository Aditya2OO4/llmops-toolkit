"""Committed Grafana dashboards match the generator, and every panel is well-formed."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gen_dashboards  # noqa: E402
from gen_backend_dashboard import backend  # noqa: E402
from gen_evals_dashboard import evals  # noqa: E402
from gen_llm_dashboard import llm  # noqa: E402
from gen_traces_dashboard import traces  # noqa: E402

BUILDERS = {
    "overview": gen_dashboards.overview,
    "backend": backend,
    "llm": llm,
    "traces": traces,
    "evals": evals,
}


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_committed_json_matches_generator(name):
    committed = json.loads((gen_dashboards.OUT / f"{name}.json").read_text(encoding="utf-8"))
    assert committed == BUILDERS[name](), f"run: python scripts/gen_dashboards.py ({name})"


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_panels_are_well_formed(name):
    dash = BUILDERS[name]()
    ids = [p["id"] for p in dash["panels"]]
    assert len(ids) == len(set(ids))
    for p in dash["panels"]:
        if p["type"] == "text":
            continue
        assert p["targets"], p["title"]
        for t in p["targets"]:
            query = t.get("expr") or t.get("rawSql")
            assert query, p["title"]
            if t.get("rawSql"):  # Postgres panels follow the service/env dropdowns
                assert "'$service'" in query and "'$env'" in query, p["title"]


def test_evals_dashboard_panels():
    dash = evals()
    titles = {p["title"]: p for p in dash["panels"]}
    for title in (
        "Score per evaluator and prompt_version",
        "Pass rate per evaluator and prompt_version",
        "Score trend per run (offline)",
        "Regressions vs previous run",
        "Worst cases (failed scores)",
    ):
        assert title in titles
    trend = titles["Score per evaluator and prompt_version"]["targets"][0]
    assert "llmops_eval_score" in trend["expr"] and "prompt_version" in trend["legendFormat"]
    worst = titles["Worst cases (failed scores)"]["fieldConfig"]["overrides"]
    assert worst[0]["matcher"]["options"] == "trace_id"  # links to the trace page
    variables = {v["name"]: v for v in dash["templating"]["list"]}
    assert variables["threshold"]["query"] == "0.05"
    assert "$threshold" in titles["Regressions vs previous run"]["targets"][0]["rawSql"]
