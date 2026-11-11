"""Phase 9: `llmops eval compare` and the regression gate (exit 3)."""

from __future__ import annotations

import json
import os

import pytest
import yaml
from typer.testing import CliRunner

from llmops_cli.eval_cmd import EXIT_REGRESSION
from llmops_cli.main import app as cli_app
from llmops_toolkit.eval import compare, runner
from llmops_toolkit.eval import dataset as ds_mod
from tests.test_eval_judge import fake_llm  # noqa: F401 - fixture

DATASET = {
    "name": "gate",
    "target": "tests.test_eval_compare:versioned_target",
    "evaluators": ["keyword_match", "citation_present"],
    "cases": [
        {"id": "a", "input": {"question": "alpha"}, "expect": {"contains": ["alpha"]}},
        {"id": "b", "input": {"question": "beta"}, "expect": {"contains": ["beta"]}},
    ],
}


def versioned_target(inp: dict) -> dict:
    if os.environ[runner.PROMPT_VERSION_ENV].startswith("bad"):
        return {"answer": "dunno"}
    return {"answer": f"{inp['question']} [1]"}


def results(run_id: str, means: dict[str, float], started: float = 1.0) -> dict:
    summary = {k: {"mean": v, "pass_rate": v, "n": 2} for k, v in means.items()}
    return {"run_id": run_id, "dataset": "gate", "prompt_version": run_id, "started_at": started,
            "summary": summary}  # fmt: skip


def write(folder, data: dict):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{data['run_id']}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_compare_flags_only_drops_beyond_threshold():
    base = results("v1", {"a": 0.9, "b": 0.8, "c": 0.5, "gone": 1.0})
    new = results("v2", {"a": 0.85, "b": 0.7, "c": 0.9, "added": 0.1})
    by = {d.evaluator: d for d in compare.compare(base, new, threshold=0.05)}
    assert not by["a"].regressed  # exactly the threshold is allowed
    assert by["b"].regressed and by["b"].change == pytest.approx(-0.1)
    assert not by["c"].regressed and not by["gone"].regressed and not by["added"].regressed
    md = compare.to_markdown(base, new, list(by.values()), 0.05)
    assert "| b | 0.800 | 0.700 | -0.100 | REGRESSION |" in md
    assert "missing in candidate" in md and "missing in baseline" in md
    assert "GATE FAILED**: 1 regression(s): b" in md


def test_find_baseline(tmp_path):
    folder = tmp_path / "gate"
    old = write(folder, results("old", {"a": 1}, started=1))
    new = write(folder, results("new", {"a": 1}, started=2))
    (folder / "junk.json").write_text("not json", encoding="utf-8")
    assert compare.find_baseline("latest", tmp_path, "gate") == new
    assert compare.find_baseline("latest", tmp_path, "gate", exclude="new") == old
    assert compare.find_baseline("old", tmp_path, "gate") == old
    assert compare.find_baseline(str(old), tmp_path, "other") == old
    with pytest.raises(compare.CompareError, match="no previous run"):
        compare.find_baseline("latest", tmp_path, "empty")
    with pytest.raises(compare.CompareError, match="not found"):
        compare.find_baseline("nope", tmp_path, "gate")


def test_load_rejects_non_results(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("[]", encoding="utf-8")
    with pytest.raises(compare.CompareError, match="summary"):
        compare.load(p)


def test_cli_compare_exit_codes(tmp_path):
    base = write(tmp_path, results("v1", {"a": 0.9}))
    same = write(tmp_path, results("v1b", {"a": 0.88}))
    worse = write(tmp_path, results("v2", {"a": 0.5}))
    cli = CliRunner()
    ok = cli.invoke(cli_app, ["eval", "compare", str(base), str(same)])
    assert ok.exit_code == 0 and "GATE PASSED" in ok.stdout
    bad = cli.invoke(cli_app, ["eval", "compare", str(base), str(worse)])
    assert bad.exit_code == EXIT_REGRESSION == 3 and "REGRESSION" in bad.stdout
    loose = cli.invoke(cli_app, ["eval", "compare", str(base), str(worse), "--threshold", "0.5"])
    assert loose.exit_code == 0
    missing = cli.invoke(cli_app, ["eval", "compare", str(base), str(tmp_path / "no.json")])
    assert missing.exit_code == 1 and "not found" in missing.output


def _run(cli, yaml_path, out, *args):
    cmd = ["eval", "run", str(yaml_path), "--no-send", "--out", str(out), *args]
    return cli.invoke(cli_app, cmd)


def test_cli_run_gate_against_latest_baseline(tmp_path):
    yaml_path = tmp_path / "gate.yaml"
    yaml_path.write_text(yaml.safe_dump(DATASET), encoding="utf-8")
    cli = CliRunner()
    first = _run(cli, yaml_path, tmp_path, "-p", "v1", "--baseline", "latest")
    assert first.exit_code == 1 and "no previous run" in first.output  # nothing to compare yet
    assert _run(cli, yaml_path, tmp_path, "-p", "v1").exit_code == 0
    again = _run(cli, yaml_path, tmp_path, "-p", "v1", "--baseline", "latest")
    assert again.exit_code == 0 and "GATE PASSED" in again.stdout
    bad = _run(cli, yaml_path, tmp_path, "-p", "bad-v1", "--baseline", "latest")
    assert bad.exit_code == EXIT_REGRESSION, bad.output
    assert "| keyword_match | 1.000 | 0.000 | -1.000 | REGRESSION |" in bad.stdout
    assert len(list((tmp_path / "gate").glob("*.json"))) == 3  # failing runs are still saved


def test_demo_pipeline_degraded_prompt_fails_gate(fake_llm, tmp_path):  # noqa: F811
    """The CI scenario offline: demo pipeline + fake judge, v1 baseline vs bad-v1."""
    ds = ds_mod.load("evals/example/research_assistant.yaml")
    base = runner.run(ds, "v1")
    bad = runner.run(ds, "bad-v1")
    from llmops_toolkit.eval import report

    b = compare.load(report.save(base, tmp_path))
    n = compare.load(report.save(bad, tmp_path))
    assert b["summary"]["faithfulness"]["mean"] == 1.0
    assert b["summary"]["relevance"]["mean"] >= 0.75
    assert b["summary"]["recall_at_k"]["mean"] == pytest.approx(0.9)  # vector-db misses one
    deltas = {d.evaluator: d for d in compare.compare(b, n)}
    assert {k for k, d in deltas.items() if d.regressed} >= {
        "faithfulness",
        "relevance",
        "citation_present",
    }
    assert not deltas["recall_at_k"].regressed and not deltas["context_precision"].regressed
    meta = b["cases"][0]["scores"]["faithfulness"]["meta"]
    assert meta["judge.model"] == "fake-judge" and len(meta["judge.prompt_hash"]) == 16
