"""Response models of AI usage and the metric series (docs/UI_API.md)."""

from __future__ import annotations

from typing import Literal

from llmops_server.api_ui.models import AiSpend, Range, _Model

SeriesMetric = Literal[
    "requests", "failed_requests", "typical_ms", "slow_ms", "ai_cost_usd", "ai_tokens", "quality"
]


class Marker(_Model):
    ts: float
    label: str


class Series(_Model):
    """docs/UI_API.md: points [[ts, value]], usual [[ts, low, high]] or null, markers."""

    metric: SeriesMetric
    unit: Literal["requests", "ms", "usd", "tokens", "score"]
    step_s: int
    points: list[tuple[float, float | None]]
    usual: list[tuple[float, float, float]] | None
    markers: list[Marker]


class AiGroup(_Model):
    """One bar on AI usage: a model, or a prompt version ("" = calls without one)."""

    name: str
    provider: str | None  # set for models
    calls: int
    cost_usd: float
    typical_ms: float | None  # from latency buckets
    failed: int
    approx: bool = True


class ExpensiveRequest(_Model):
    trace_id: str
    ts: float
    what: str | None  # "POST /apply"; None when the AI call had no incoming request
    calls: int
    cost_usd: float
    model: str


class AiUsage(_Model):
    app: str
    env: str
    range: Range
    generated_at: float
    spend: AiSpend
    by_model: list[AiGroup]
    by_prompt_version: list[AiGroup]
    expensive: list[ExpensiveRequest]
