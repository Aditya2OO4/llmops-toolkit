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

    def setting(self, key: str, default: Any = None) -> Any:
        """Per-case `expect` wins over dataset-level evaluator params."""
        return self.case.expect.get(key, self.params.get(key, default))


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
