"""Response models of Requests and the request story (docs/UI_API.md)."""

from __future__ import annotations

from typing import Any, Literal

from llmops_server.api_ui.models import _Model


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
    step_id: str | None = None  # the step of the App map this span belongs to (U-1, A6)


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
