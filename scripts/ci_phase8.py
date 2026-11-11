"""Phase 8 checks: `llmops eval run evals/example/...` against the demo pipeline prints a
report with per-evaluator means, writes eval rows, and links scores to traces."""

from __future__ import annotations

import os
import re
import subprocess
import sys

from ci_lib import API_KEY, SERVER, check
from ci_phase4 import SERVICE, _prom_via_grafana
from ci_phase5 import sql_at_least
from ci_phase6 import FAKE_LLM_PORT

DATASET = "evals/example/research_assistant.yaml"
EVALUATORS = (
    "valid_json",
    "citation_present",
    "keyword_match",
    "deny_list",
    "latency_budget",
    "schema_match",
)


def _run_eval(
    prompt_version: str, *extra: str, dataset: str = DATASET
) -> subprocess.CompletedProcess:
    fake_llm = f"http://127.0.0.1:{FAKE_LLM_PORT}/v1"
    env = {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": "ci",
        "LLMOPS_DEMO_LLM_BASE_URL": fake_llm,
        # Phase 9 judge evaluators: the fake LLM, never a real provider in CI
        "LLMOPS_JUDGE_PROVIDER": "fake",
        "LLMOPS_JUDGE_MODEL": "fake-judge",
        "LLMOPS_JUDGE_BASE_URL": fake_llm,
    }
    cmd = [
        sys.executable,
        "-m",
        "llmops_cli.main",
        "eval",
        "run",
        dataset,
        "-p",
        prompt_version,
        *extra,
    ]
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=180)


def run() -> None:
    proc = _run_eval("v1")
    print(proc.stdout)  # the report is part of the CI evidence
    match = re.search(r"run_id: (\S+)", proc.stdout)
    run_id = match.group(1) if match else ""

    def exited_ok() -> str | None:
        if proc.returncode != 0:
            return f"exit {proc.returncode}: {proc.stderr[-400:]}"
        return None if run_id else "no run_id in output"

    check("llmops eval run exits 0", exited_ok)

    def report_has_means() -> str | None:
        missing = [
            n for n in EVALUATORS if not re.search(rf"\| {n} \| \d\.\d{{3}} \|", proc.stdout)
        ]
        return f"no mean row for: {missing}" if missing else None

    check("report prints per-evaluator means", report_has_means)
    check(
        "eval_runs row",
        sql_at_least(
            f"SELECT count(*) FROM eval_runs WHERE run_id='{run_id}' AND service='{SERVICE}' "
            "AND prompt_version='v1' AND mode='offline'"
        ),
    )
    check(
        "eval_scores rows (6 cases x evaluators)",
        sql_at_least(f"SELECT count(*) FROM eval_scores WHERE run_id='{run_id}'", 30),
    )
    check(
        "all 6 evaluators stored",
        sql_at_least(
            f"SELECT count(DISTINCT evaluator) FROM eval_scores WHERE run_id='{run_id}'", 6
        ),
    )
    check(
        "failing case stored with reason",
        sql_at_least(
            f"SELECT count(*) FROM eval_scores WHERE run_id='{run_id}' AND case_id='fine-tuning' "
            "AND NOT passed AND reason IS NOT NULL",
            2,
        ),
    )
    check(
        "scores link to traces (eval span + LLM call)",
        sql_at_least(
            "SELECT count(DISTINCT e.trace_id) FROM eval_scores e "
            "JOIN spans s ON s.trace_id = e.trace_id AND s.name LIKE 'eval research_assistant/%' "
            "JOIN llm_calls l ON l.trace_id = e.trace_id "
            f"WHERE e.run_id='{run_id}' AND l.prompt_version='v1'",
            6,
        ),
    )
    check(
        "metric llmops_eval_score (offline, v1)",
        _prom_via_grafana(
            f'llmops_eval_score{{service="{SERVICE}",mode="offline",prompt_version="v1",'
            'evaluator="keyword_match"}'
        ),
    )
    check(
        "metric llmops_eval_pass_rate",
        _prom_via_grafana(
            f'llmops_eval_pass_rate{{service="{SERVICE}",mode="offline",prompt_version="v1"}}'
        ),
    )
