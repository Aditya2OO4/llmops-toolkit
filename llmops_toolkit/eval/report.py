"""Eval report: markdown for humans, JSON for machines (and for `llmops eval compare`)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from llmops_toolkit.eval.runner import RunResult


def to_dict(result: RunResult) -> dict[str, Any]:
    return {
        "run_id": result.run_id,
        "dataset": result.dataset,
        "service": result.service,
        "prompt_version": result.prompt_version,
        "git_sha": result.git_sha,
        "started_at": result.started_at,
        "summary": result.summary(),
        "cases": [
            {
                "case_id": c.case_id,
                "latency_s": c.latency_s,
                "error": c.error,
                "trace_id": c.trace_id,
                "scores": {
                    name: {
                        "value": s.value,
                        "passed": s.passed,
                        "reason": s.reason,
                        "raw": s.raw,
                        **({"meta": s.meta} if s.meta else {}),
                    }
                    for name, s in c.scores.items()
                },
            }
            for c in result.cases
        ],
    }


def to_markdown(result: RunResult, max_failures: int = 20) -> str:
    started = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(result.started_at))
    lines = [
        f"# Eval `{result.dataset}` - prompt_version `{result.prompt_version}`",
        "",
        f"run_id `{result.run_id}` | {len(result.cases)} cases | started {started}"
        + (f" | git {result.git_sha[:12]}" if result.git_sha else ""),
        "",
        "| evaluator | mean | pass rate | n |",
        "|---|---:|---:|---:|",
    ]
    for name, s in result.summary().items():
        lines.append(f"| {name} | {s['mean']:.3f} | {s['pass_rate']:.0%} | {int(s['n'])} |")
    judges = sorted(
        {
            (
                m["judge.provider"],
                m["judge.model"],
                name,
                m["judge.rubric_version"],
                m["judge.prompt_hash"],
            )
            for c in result.cases
            for name, sc in c.scores.items()
            if (m := sc.meta) and "judge.model" in m
        }
    )
    if judges:
        lines += [
            "",
            "Judge: "
            + "; ".join(f"`{n}` {p}/{m} rubric v{v} hash {h}" for p, m, n, v, h in judges),
        ]
    failures = sorted(
        ((c, name, s) for c in result.cases for name, s in c.scores.items() if not s.passed),
        key=lambda item: item[2].value,
    )
    errors = [c for c in result.cases if c.error]
    if errors:
        lines += ["", f"**{len(errors)} case(s) raised** - their scores are 0."]
    lines += ["", f"## Failures ({len(failures)})" if failures else "## Failures: none"]
    if failures:
        lines += ["", "| case | evaluator | value | reason | trace |", "|---|---|---:|---|---|"]
        for c, name, s in failures[:max_failures]:
            reason = (s.reason or "").replace("|", "\\|").replace("\n", " ")[:120]
            lines.append(f"| {c.case_id} | {name} | {s.value:.2f} | {reason} | `{c.trace_id}` |")
        if len(failures) > max_failures:
            lines.append(f"| ... {len(failures) - max_failures} more | | | | |")
    return "\n".join(lines) + "\n"


def save(result: RunResult, out_dir: str | Path) -> Path:
    """Write <out>/<dataset>/<run_id>.json and .md; return the JSON path."""
    folder = Path(out_dir) / result.dataset
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{result.run_id}.json"
    path.write_text(json.dumps(to_dict(result), indent=2, default=str), encoding="utf-8")
    path.with_suffix(".md").write_text(to_markdown(result), encoding="utf-8")
    return path
