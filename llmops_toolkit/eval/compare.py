"""Compare two eval runs (results JSON from `report.save`) - the CI regression gate.

A regression is an evaluator whose mean dropped by MORE than `threshold` (0..1 scale)
versus the baseline. Evaluators missing on either side are listed but never fail the gate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_THRESHOLD = 0.05


class CompareError(ValueError):
    pass


@dataclass
class Delta:
    evaluator: str
    base: float | None
    new: float | None
    regressed: bool

    @property
    def change(self) -> float | None:
        if self.base is None or self.new is None:
            return None
        return self.new - self.base


def load(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CompareError(f"{p}: file not found") from exc
    except ValueError as exc:
        raise CompareError(f"{p}: not a results JSON ({exc})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("summary"), dict):
        raise CompareError(f"{p}: no 'summary' - is this an `llmops eval run` results file?")
    return data


def find_baseline(spec: str, out_dir: str | Path, dataset: str, exclude: str = "") -> Path:
    """`spec` is a results JSON path, a run_id in <out>/<dataset>/, or 'latest'
    (the most recently started run there, other than `exclude`)."""
    if spec != "latest":
        path = Path(spec)
        if path.suffix != ".json":
            path = Path(out_dir) / dataset / f"{spec}.json"
        if not path.exists():
            raise CompareError(f"baseline not found: {path}")
        return path
    runs = []
    for path in (Path(out_dir) / dataset).glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("run_id") != exclude:
            runs.append((float(data.get("started_at") or 0), path))
    if not runs:
        raise CompareError(f"no previous run of '{dataset}' in {Path(out_dir) / dataset}")
    return max(runs)[1]


def compare(
    base: dict[str, Any], new: dict[str, Any], threshold: float = DEFAULT_THRESHOLD
) -> list[Delta]:
    names = sorted(set(base["summary"]) | set(new["summary"]))
    deltas = []
    for name in names:
        b = base["summary"].get(name, {}).get("mean")
        n = new["summary"].get(name, {}).get("mean")
        regressed = b is not None and n is not None and (b - n) > threshold + 1e-9
        deltas.append(Delta(name, b, n, regressed))
    return deltas


def _fmt(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:+.3f}" if signed else f"{value:.3f}"


def to_markdown(
    base: dict[str, Any], new: dict[str, Any], deltas: list[Delta], threshold: float
) -> str:
    regressions = [d for d in deltas if d.regressed]
    lines = [
        f"# Compare `{new.get('dataset')}`: `{base.get('prompt_version')}` -> "
        f"`{new.get('prompt_version')}`",
        "",
        f"baseline `{base.get('run_id')}` | candidate `{new.get('run_id')}` | "
        f"threshold {threshold:.3f}",
        "",
        "| evaluator | baseline | candidate | delta | result |",
        "|---|---:|---:|---:|---|",
    ]
    for d in deltas:
        if d.regressed:
            result = "REGRESSION"
        elif d.base is None or d.new is None:
            result = "missing in " + ("baseline" if d.base is None else "candidate")
        else:
            result = "ok"
        lines.append(
            f"| {d.evaluator} | {_fmt(d.base)} | {_fmt(d.new)} | {_fmt(d.change, True)} "
            f"| {result} |"
        )
    lines.append("")
    if regressions:
        names = ", ".join(d.evaluator for d in regressions)
        lines.append(f"**GATE FAILED**: {len(regressions)} regression(s): {names}")
    else:
        lines.append("**GATE PASSED**: no evaluator mean dropped more than the threshold")
    return "\n".join(lines) + "\n"
