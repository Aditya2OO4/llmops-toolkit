"""Response models of the UI read API (docs/UI_API.md).

The OpenAPI schema and ui/src/api/types.ts are generated from these models.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Range = Literal["1h", "6h", "24h", "7d"]
AppState = Literal["ok", "attention", "critical", "silent"]
VerdictLevel = Literal["ok", "attention", "critical", "silent", "no_data"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorBody(_Model):
    code: Literal["not_found", "bad_request", "unauthorized", "server_error"]
    message: str


class ErrorResponse(_Model):
    error: ErrorBody


class AppItem(_Model):
    app: str
    env: str  # most recently active environment
    envs: list[str]
    last_event_at: float
    state: AppState


class AppsResponse(_Model):
    items: list[AppItem]
    next_cursor: str | None = None


class SetupStatus(_Model):
    server_url: str
    api_key_hint: str | None
    api_key: str | None  # full key only in local mode (no UI auth)
    events_total: int
    first_event_at: float | None
    apps_seen: list[str]
    version: str


class Verdict(_Model):
    level: VerdictLevel
    top_insight_id: str | None = None
    silent_minutes: int | None = None


class PulseMinute(_Model):
    ts: float
    requests: int
    failed: int
    slow: bool


class PulseSummary(_Model):
    normal: int
    failing: int
    slow: int
    silent: int


class Pulse(_Model):
    minutes: list[PulseMinute]
    summary: PulseSummary


class Reliability(_Model):
    ok_ratio: float | None
    previous_ok_ratio: float | None
    requests: int


class Speed(_Model):
    typical_ms: float | None
    slow_ms: float | None
    usual_typical_ms: float | None
    usual_slow_ms: float | None
    approx: bool = True


class AiSpend(_Model):
    cost_usd: float
    per_request_usd: float | None
    usual_cost_usd: float | None
    calls: int


class Quality(_Model):
    score: float
    previous_score: float | None
    version: str
    previous_version: str | None
    kind: Literal["test_run", "live_sample"]


class Vitals(_Model):
    reliability: Reliability
    speed: Speed
    ai_spend: AiSpend
    quality: Quality | None


class InsightLink(_Model):
    kind: Literal["requests", "logs", "ai", "quality"]
    label: str
    query: dict[str, str]


class InsightEvidence(_Model):
    numbers: dict[str, float]
    links: list[InsightLink]


class Insight(_Model):
    """docs/INSIGHTS.md Section 2. `last_seen` of a resolved finding is when it was resolved."""

    id: str
    rule_id: str
    app: str
    env: str
    severity: Literal["action", "look", "fyi"]
    status: Literal["open", "resolved"]
    first_seen: float
    last_seen: float
    snoozed_until: float | None
    title: str
    why_it_matters: str
    what_to_check: list[str]
    evidence: InsightEvidence
    how_decided: str


class InsightsResponse(_Model):
    items: list[Insight]
    next_cursor: str | None = None


class RequestRow(_Model):
    """One row on Requests: time, what, how long, outcome, AI cost (PRODUCT_UX 5.3)."""

    trace_id: str
    ts: float
    method: str
    route: str
    status: int | None
    duration_ms: float
    outcome: Literal["ok", "failed"]
    ai_calls: int
    ai_cost_usd: float | None  # None when the request made no AI calls


class RequestsResponse(_Model):
    items: list[RequestRow]
    next_cursor: str | None = None
    total: int  # rows matching the tab, route and range (for the answer sentence)


class StoryHttp(_Model):
    method: str
    route: str
    status: int | None


class StoryHeadline(_Model):
    ai_ms: float
    ai_share: float
    model: str | None
    provider: str | None


class StoryAi(_Model):
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class StoryStep(_Model):
    span_id: str
    parent_id: str | None
    offset_ms: float
    duration_ms: float
    kind: str
    label: str  # final user-facing text: span kind through the glossary
    detail: str
    status: Literal["ok", "error"]


class StoryLog(_Model):
    ts: float
    offset_ms: float
    level: str
    message: str


class StoryRaw(_Model):
    spans: list[dict[str, Any]]


class RequestStory(_Model):
    trace_id: str
    app: str
    env: str
    started_at: float
    total_ms: float
    outcome: Literal["ok", "failed"]
    http: StoryHttp | None  # None for a trace without an incoming request (a background job)
    headline: StoryHeadline
    ai: StoryAi
    steps: list[StoryStep]
    logs: list[StoryLog]
    raw: StoryRaw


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


class Change(_Model):
    ts: float
    kind: Literal["prompt_version", "app_version"]
    label: str


class Summary(_Model):
    app: str
    env: str
    range: Range
    generated_at: float
    verdict: Verdict
    requests_total: int
    pulse: Pulse
    vitals: Vitals
    insights: list[Insight]
    changes: list[Change]
