"""Evaluator registry. An evaluator scores one case: a Score, or None = not applicable."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from llmops_toolkit.eval.dataset import Case


@dataclass
class Score:
    value: float  # normalised 0..1 (contract)
    passed: bool
    reason: str | None = None
    raw: float | None = None
    meta: dict[str, Any] | None = None  # e.g. judge model / rubric version / prompt hash

    def __post_init__(self) -> None:
        v = float(self.value)
        self.value = min(1.0, max(0.0, v)) if math.isfinite(v) else 0.0
        if self.reason is not None:
            self.reason = str(self.reason)[:1024]


@dataclass
class Context:
    case: Case
    output: Any
    latency_s: float
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """The output as text: a string, the 'answer'/'text'/'output' field, or JSON."""
        out = self.output
        if isinstance(out, str):
            return out
        if isinstance(out, dict):
            for key in ("answer", "text", "output"):
                if isinstance(out.get(key), str):
                    return out[key]
        return json.dumps(out, default=str)

    @property
    def question(self) -> str:
        """The case input as text: a string, or its 'question'/'query'/'input' field."""
        inp = self.case.input
        if isinstance(inp, dict):
            for key in ("question", "query", "input"):
                if isinstance(inp.get(key), str):
                    return inp[key]
            return ""
        return inp if isinstance(inp, str) else ""

    @property
    def contexts(self) -> list[str]:
        """Retrieved passages: output 'contexts'/'context', else the case's expect 'context'."""
        out = self.output if isinstance(self.output, dict) else {}
        value = out.get("contexts", out.get("context", self.case.expect.get("context")))
        return _str_list(value)

    @property
    def retrieved(self) -> list[str]:
        """Ranked retrieved document ids: output 'retrieved' (or the `retrieved_field` setting)."""
        out = self.output if isinstance(self.output, dict) else {}
        return _str_list(out.get(self.setting("retrieved_field", "retrieved")))

    def setting(self, key: str, default: Any = None) -> Any:
        """Per-case `expect` wins over dataset-level evaluator params."""
        return self.case.expect.get(key, self.params.get(key, default))


def _str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(v) for v in value if v is not None and str(v)]
    return []


EvalFn = Callable[[Context], "Score | None"]
_REGISTRY: dict[str, EvalFn] = {}


def evaluator(name: str) -> Callable[[EvalFn], EvalFn]:
    def register(fn: EvalFn) -> EvalFn:
        _REGISTRY[name] = fn
        return fn

    return register


def get(name: str) -> EvalFn:
    return _REGISTRY[name]


def names() -> set[str]:
    return set(_REGISTRY)
