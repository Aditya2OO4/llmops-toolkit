from __future__ import annotations

import asyncio
import json
import os

import pytest
from typer.testing import CliRunner

from llmops_cli.main import app as cli_app
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime
from llmops_toolkit.eval import dataset as ds_mod
from llmops_toolkit.eval import report, runner
from tests.test_sdk_core import FakeClient, start

GOOD = {
    "name": "unit",
    "service": "unit-svc",
    "target": "tests.test_eval_runner:echo_target",
    "evaluators": ["keyword_match", {"name": "latency_budget", "max_latency_s": 5}],
    "cases": [
        {"id": "a", "input": {"question": "alpha"}, "expect": {"contains": ["alpha"]}},
        {"id": "b", "input": {"question": "beta"}, "expect": {"contains": ["gamma"]}},
        {"id": "boom", "input": {"question": "raise"}},
    ],
}


def echo_target(inp: dict) -> dict:
    if inp["question"] == "raise":
        raise RuntimeError("target exploded")
    seen_version.append(os.environ.get(runner.PROMPT_VERSION_ENV))
    return {"answer": f"you asked about {inp['question']}"}


seen_version: list = []


# ---- dataset --------------------------------------------------------------------------
def test_parse_valid_dataset():
    ds = ds_mod.parse(GOOD)
    assert ds.name == "unit" and [c.id for c in ds.cases] == ["a", "b", "boom"]
    assert ds.evaluators[1].params == {"max_latency_s": 5}


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"name": "bad name!"}, "'name'"),
        ({"target": "no_colon"}, "'target'"),
        ({"service": "Upper"}, "'service'"),
        ({"cases": []}, "non-empty"),
        ({"cases": [{"id": "x"}]}, "needs 'id' and 'input'"),
        ({"cases": [{"id": "x", "input": 1}, {"id": "x", "input": 2}]}, "duplicate"),
        ({"cases": [{"id": "x", "input": 1, "expect": [1]}]}, "'expect'"),
        ({"evaluators": ["nope"]}, "unknown evaluator 'nope'"),
        ({"evaluators": [{"params": 1}]}, "evaluator entries"),
    ],
)
def test_dataset_validation_errors(patch, message):
    with pytest.raises(ds_mod.DatasetError, match=message):
        ds_mod.parse({**GOOD, **patch})


def test_load_errors_name_the_file(tmp_path):
    with pytest.raises(ds_mod.DatasetError, match="file not found"):
        ds_mod.load(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: [unclosed", encoding="utf-8")
    with pytest.raises(ds_mod.DatasetError, match="invalid YAML"):
        ds_mod.load(bad)


def test_resolve_target_errors():
    with pytest.raises(ds_mod.DatasetError, match="cannot import"):
        ds_mod.resolve_target("no_such_module:fn")
    with pytest.raises(ds_mod.DatasetError, match="not callable"):
        ds_mod.resolve_target("tests.test_eval_runner:GOOD")


def test_example_dataset_in_repo_is_valid():
    ds = ds_mod.load("evals/example/research_assistant.yaml")
    assert ds.service == "demo" and len(ds.cases) >= 5 and len(ds.evaluators) == 10


# ---- runner -----------------------------------------------------------------------------
def test_run_scores_cases_emits_contract_valid_eval_events():
    client = FakeClient()
    start(client)
    seen_version.clear()
    result = runner.run(ds_mod.parse(GOOD), prompt_version="v9")
    _runtime.shutdown(5)
    assert seen_version == ["v9", "v9"]  # target sees the prompt version
    assert os.environ.get(runner.PROMPT_VERSION_ENV) is None  # restored afterwards

    by_case = {c.case_id: c for c in result.cases}
    assert by_case["a"].scores["keyword_match"].passed
    assert not by_case["b"].scores["keyword_match"].passed
    boom = by_case["boom"]
    assert boom.error.startswith("RuntimeError") and boom.scores["latency_budget"].value == 0
    assert "keyword_match" in boom.scores  # errors score 0 even where expect is missing

    evals = [e for e in client.events if e["type"] == "eval"]
    assert len(evals) == 6
    for e in evals:
        parsed = parse_event(e)
        assert parsed.run_id == result.run_id and parsed.mode == "offline"
        assert parsed.prompt_version == "v9"
    case_spans = {e["trace_id"] for e in client.events if e["type"] == "span"}
    assert {e["trace_id"] for e in evals} <= case_spans  # scores link to the case traces

    s = result.summary()
    assert s["keyword_match"]["mean"] == pytest.approx(1 / 3)
    assert s["latency_budget"]["pass_rate"] == pytest.approx(2 / 3)


def test_async_target_and_evaluator_crash(monkeypatch):
    async def target(inp):
        await asyncio.sleep(0)
        return "async answer alpha"

    from llmops_toolkit.eval.evaluators import registry

    monkeypatch.setitem(registry._REGISTRY, "keyword_match", lambda ctx: 1 / 0)
    result = runner.run(ds_mod.parse({**GOOD, "cases": GOOD["cases"][:1]}), target=target)
    sc = result.cases[0].scores
    assert sc["latency_budget"].passed
    assert not sc["keyword_match"].passed and "ZeroDivisionError" in sc["keyword_match"].reason


def test_run_id_fits_contract():
    rid = runner.new_run_id("x" * 80, "y" * 80)
    assert len(rid) <= 64


# ---- report + CLI --------------------------------------------------------------------------
def test_report_markdown_and_json(tmp_path):
    result = runner.run(ds_mod.parse(GOOD), prompt_version="v1")
    md = report.to_markdown(result)
    assert "| keyword_match | 0.333 | 33% | 3 |" in md
    assert "missing: gamma" in md and "1 case(s) raised" in md
    path = report.save(result, tmp_path)
    data = json.loads(path.read_text())
    assert data["run_id"] == result.run_id and data["summary"]["keyword_match"]["n"] == 3
    assert path.with_suffix(".md").exists()


def test_cli_eval_run_no_send(tmp_path):
    yaml_path = tmp_path / "unit.yaml"
    import yaml

    yaml_path.write_text(yaml.safe_dump(GOOD), encoding="utf-8")
    result = CliRunner().invoke(
        cli_app, ["eval", "run", str(yaml_path), "-p", "v2", "--no-send", "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert "| keyword_match |" in result.stdout and "run_id: unit-v2-" in result.stdout
    assert list((tmp_path / "unit").glob("*.json"))


def test_cli_bad_dataset_exits_1(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: x\n", encoding="utf-8")
    result = CliRunner().invoke(cli_app, ["eval", "run", str(bad), "--no-send"])
    assert result.exit_code == 1 and "error:" in result.output


def test_cli_exit_2_when_scores_cannot_be_delivered(tmp_path, monkeypatch):
    yaml_path = tmp_path / "unit.yaml"
    import yaml

    yaml_path.write_text(yaml.safe_dump({**GOOD, "cases": GOOD["cases"][:1]}), encoding="utf-8")
    monkeypatch.setenv("LLMOPS_URL", "http://127.0.0.1:1")
    result = CliRunner().invoke(cli_app, ["eval", "run", str(yaml_path), "--out", str(tmp_path)])
    assert result.exit_code == 2 and "not delivered" in result.output
