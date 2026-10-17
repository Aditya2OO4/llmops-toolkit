"""Run a dataset: call the target per case inside a span, score it, emit `eval` events.

Each case (target call + scoring) runs inside `eval <dataset>/<case>` so the scores share a
trace_id with the spans and LLM calls the target and the judge produced (click from a score to
the trace page).
"""

from __future__ import annotations

import asyncio
import inspect
import os
import secrets
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import mean
from typing import Any

from llmops_toolkit import _runtime
from llmops_toolkit.eval.dataset import Case, Dataset, resolve_target
from llmops_toolkit.eval.evaluators import registry
from llmops_toolkit.eval.evaluators.registry import Context, Score
from llmops_toolkit.spans import span

PROMPT_VERSION_ENV = "LLMOPS_PROMPT_VERSION"  # set for the target while it runs


@dataclass
class CaseResult:
    case_id: str
    output: Any
    latency_s: float
    error: str | None
    trace_id: str
    scores: dict[str, Score] = field(default_factory=dict)


@dataclass
class RunResult:
    run_id: str
    dataset: str
    service: str | None
    prompt_version: str
    git_sha: str | None
    started_at: float
    cases: list[CaseResult] = field(default_factory=list)

    def summary(self) -> dict[str, dict[str, float]]:
        """{evaluator: {"mean", "pass_rate", "n"}} over the cases where it applied."""
        out: dict[str, dict[str, float]] = {}
        names = sorted({n for c in self.cases for n in c.scores})
        for name in names:
            scores = [c.scores[name] for c in self.cases if name in c.scores]
            out[name] = {
                "mean": mean(s.value for s in scores),
                "pass_rate": sum(s.passed for s in scores) / len(scores),
                "n": len(scores),
            }
        return out


def git_sha() -> str | None:
    sha = os.getenv("GITHUB_SHA") or os.getenv("LLMOPS_GIT_SHA")
    if not sha:
        try:
            sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            sha = ""
    return sha[:40] or None


def new_run_id(dataset: str, prompt_version: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    return f"{dataset[:24]}-{prompt_version[:16]}-{stamp}-{secrets.token_hex(2)}"[:64]


def _call(target: Callable[..., Any], value: Any) -> Any:
    result = target(value)
    if inspect.isawaitable(result):
        return asyncio.run(result)
    return result


def _score(
    spec_name: str, params: dict, case: Case, output: Any, latency: float, error: str | None
) -> Score | None:
    if error is not None:
        return Score(0.0, False, f"target raised {error}")
    try:
        return registry.get(spec_name)(Context(case, output, latency, params))
    except Exception as exc:  # noqa: BLE001 - one bad evaluator must not stop the run
        return Score(0.0, False, f"evaluator error: {type(exc).__name__}: {exc}")


def _emit(result: RunResult, case: CaseResult, name: str, score: Score) -> None:
    _runtime.emit(
        {
            "type": "eval",
            "ts": time.time(),
            "run_id": result.run_id,
            "case_id": case.case_id,
            "evaluator": name[:64],
            "value": score.value,
            "raw": score.raw,
            "passed": score.passed,
            "reason": score.reason,
            "prompt_version": result.prompt_version[:64],
            "mode": "offline",
            "trace_id": case.trace_id,
            "git_sha": result.git_sha,
        }
    )


def run(
    dataset: Dataset,
    prompt_version: str | None = None,
    target: Callable[..., Any] | None = None,
    on_case: Callable[[CaseResult], None] | None = None,
) -> RunResult:
    version = prompt_version or dataset.prompt_version or "unversioned"
    result = RunResult(
        run_id=new_run_id(dataset.name, version),
        dataset=dataset.name,
        service=dataset.service,
        prompt_version=version,
        git_sha=git_sha(),
        started_at=time.time(),
    )
    fn = target or resolve_target(dataset.target)
    previous = os.environ.get(PROMPT_VERSION_ENV)
    os.environ[PROMPT_VERSION_ENV] = version
    try:
        for case in dataset.cases:
            attrs = {
                "eval.dataset": dataset.name,
                "eval.case": case.id,
                "eval.run_id": result.run_id,
            }
            with span(f"eval {dataset.name}/{case.id}", attrs=attrs) as sp:
                t0 = time.perf_counter()
                output, error = None, None
                try:
                    output = _call(fn, case.input)
                except Exception as exc:  # noqa: BLE001 - a failing case is a result, not a crash
                    error = f"{type(exc).__name__}: {exc}"
                latency = time.perf_counter() - t0
                cr = CaseResult(case.id, output, latency, error, sp.trace_id)
                # scored inside the case span so judge calls land in the same trace
                for spec in dataset.evaluators:
                    score = _score(spec.name, spec.params, case, output, latency, error)
                    if score is not None:
                        cr.scores[spec.name] = score
                        _emit(result, cr, spec.name, score)
            result.cases.append(cr)
            if on_case:
                on_case(cr)
    finally:
        if previous is None:
            os.environ.pop(PROMPT_VERSION_ENV, None)
        else:
            os.environ[PROMPT_VERSION_ENV] = previous
    return result
