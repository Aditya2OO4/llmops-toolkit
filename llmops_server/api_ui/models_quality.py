"""Response models of Quality and the change list (docs/UI_API.md)."""

from __future__ import annotations

from typing import Literal

from llmops_server.api_ui.models import Change, Range, _Model

RunKind = Literal["test_run", "live_sample"]


class QualityVersion(_Model):
    """One prompt version: its latest test run, else its latest live sample (scores 0-100)."""

    version: str
    kind: RunKind
    run_id: str
    runs: int  # runs of this kind for the version
    cases: int
    score: float
    last_run_at: float


class QualityVersions(_Model):
    app: str
    items: list[QualityVersion]  # newest first


class CompareSide(_Model):
    version: str
    run_id: str
    cases: int
    kind: RunKind


class CheckCompare(_Model):
    evaluator: str
    label: str  # friendly check name (PRODUCT_UX Section 8)
    a: float
    b: float
    change: float  # b - a in points
    verdict: Literal["better", "same", "worse"]  # "same" = within +/- 2 points


class WorseCase(_Model):
    case_id: str
    evaluator: str  # its friendly label is on the matching check
    a: float
    b: float
    input: str | None  # None unless content capture was on when the run happened
    output: str | None
    trace_id: str | None


class QualityCompare(_Model):
    a: CompareSide
    b: CompareSide
    checks: list[CheckCompare]
    worse_cases: list[WorseCase]


class ChangesResponse(_Model):
    app: str
    env: str
    range: Range
    items: list[Change]
