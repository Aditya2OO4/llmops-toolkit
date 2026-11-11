"""Phase 9 checks: judge + retrieval evaluators, and the regression gate.

Runs after Phase 8, whose v1 run is the first baseline in .llmops/evals/research_assistant/.
1. v1 again with `--baseline latest` -> the gate PASSES (exit 0): it is not always red.
2. the degraded prompt `bad-v1` with `--baseline latest` -> the gate FAILS (exit 3).
3. `llmops eval compare <v1.json> <bad.json>` -> exit 3 as well.
Judge calls go to the fake LLM (`fake-judge`); judge model, rubric version and prompt hash
must be stored on the judge spans of the scored traces.
"""

from __future__ import annotations

import re
import subprocess
import sys

from ci_lib import check
from ci_phase4 import SERVICE, _prom_via_grafana
from ci_phase5 import sql_at_least
from ci_phase8 import _run_eval

from llmops_toolkit.eval.evaluators.judge import RUBRICS

EXIT_REGRESSION = 3
REGRESSED = ("faithfulness", "relevance", "citation_present")


def _field(proc: subprocess.CompletedProcess, name: str) -> str:
    match = re.search(rf"^{name}: (\S+)", proc.stdout, re.M)
    return match.group(1) if match else ""


def _exit_is(proc: subprocess.CompletedProcess, code: int, marker: str):
    def check_fn() -> str | None:
        if proc.returncode != code:
            return f"exit {proc.returncode}, expected {code}: {proc.stderr[-400:]}"
        return None if marker in proc.stdout else f"'{marker}' not in output"

    return check_fn


def run() -> None:
    good = _run_eval("v1", "--baseline", "latest")
    print(good.stdout)
    check("gate PASSES: v1 vs previous v1 (exit 0)", _exit_is(good, 0, "GATE PASSED"))

    bad = _run_eval("bad-v1", "--baseline", "latest")
    print(bad.stdout)  # the failing gate table is the phase's main evidence
    check(
        f"gate FAILS: bad-v1 vs v1 (exit {EXIT_REGRESSION})",
        _exit_is(bad, EXIT_REGRESSION, "GATE FAILED"),
    )

    def regressions_named() -> str | None:
        missing = [
            n for n in REGRESSED if not re.search(rf"\| {n} \|.*\| REGRESSION \|", bad.stdout)
        ]
        return f"not flagged as regression: {missing}" if missing else None

    check("gate names faithfulness/relevance/citations", regressions_named)

    good_json, bad_json = _field(good, "results"), _field(bad, "results")
    cmp = subprocess.run(
        [sys.executable, "-m", "llmops_cli.main", "eval", "compare", good_json, bad_json],
        capture_output=True,
        text=True,
        timeout=60,
    )
    check(
        f"llmops eval compare v1 bad-v1 (exit {EXIT_REGRESSION})",
        _exit_is(cmp, EXIT_REGRESSION, "REGRESSION"),
    )

    good_id, bad_id = _field(good, "run_id"), _field(bad, "run_id")
    for name, rubric in RUBRICS.items():
        check(
            f"judge {name}: model + rubric + hash stored",
            sql_at_least(
                "SELECT count(*) FROM eval_scores e JOIN spans s ON s.trace_id = e.trace_id "
                f"AND s.name = 'judge {name}' WHERE e.run_id = '{good_id}' "
                f"AND e.evaluator = '{name}' AND e.raw BETWEEN 1 AND 5 "
                "AND s.attrs->>'judge.model' = 'fake-judge' "
                f"AND s.attrs->>'judge.rubric_version' = '{rubric.version}' "
                f"AND s.attrs->>'judge.prompt_hash' = '{rubric.prompt_hash}'",
                5,
            ),
        )
    check(
        "judge LLM calls tracked (fake-judge)",
        sql_at_least(
            "SELECT count(*) FROM llm_calls l JOIN eval_scores e ON e.trace_id = l.trace_id "
            f"WHERE e.run_id = '{bad_id}' AND l.model = 'fake-judge'",
            5,
        ),
    )
    for name in ("recall_at_k", "context_precision"):
        check(
            f"retrieval scores stored: {name}",
            sql_at_least(
                f"SELECT count(*) FROM eval_scores WHERE run_id = '{good_id}' "
                f"AND evaluator = '{name}'",
                5,
            ),
        )
    check(
        "degraded run stored too (eval_runs bad-v1)",
        sql_at_least(
            f"SELECT count(*) FROM eval_runs WHERE run_id = '{bad_id}' AND service = '{SERVICE}' "
            "AND prompt_version = 'bad-v1'"
        ),
    )
    check(
        "metric llmops_eval_score faithfulness (bad-v1)",
        _prom_via_grafana(
            f'llmops_eval_score{{service="{SERVICE}",prompt_version="bad-v1",'
            'evaluator="faithfulness"}'
        ),
    )
