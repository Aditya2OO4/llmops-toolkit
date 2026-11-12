"""Response models of the App map (docs/UI_API.md, amendment U-1; docs/APP_MAP.md section 3.3).

The OpenAPI schema and ui/src/api/types.ts are generated from these models.
"""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field

from llmops_server.api_ui.models import Range, _Model

StepKind = Literal["http_server", "http_client", "db", "redis", "task", "llm", "internal"]
MapState = Literal["ok", "learning", "empty"]


class CodeLocation(_Model):
    """Where a step lives, as last seen. Path relative to the project root, never absolute."""

    function: str
    file: str
    line: int = Field(ge=1)
    seen_at: float


class LastFailure(_Model):
    ts: float
    trace_id: str | None  # null once the request is older than span retention
    error_type: str | None


class MapStep(_Model):
    id: str = Field(pattern=r"^st_[0-9a-f]{12}$")
    kind: StepKind
    title: str  # final user-facing text
    kind_label: str  # final user-facing text (the same sentences as the request story)
    detail: str | None
    entry: bool  # work starts here (it has calls with no parent)
    code: CodeLocation | None  # null for old SDKs and for db / http_client steps
    calls: int
    previous_calls: int | None
    failed: int
    failed_ratio: float
    previous_failed_ratio: float | None
    typical_ms: float | None
    previous_typical_ms: float | None
    approx: bool  # typical_ms comes from histogram buckets
    time_share: float = Field(ge=0, le=1)  # own time / all own time in the range
    cost_usd: float
    previous_cost_usd: float | None
    cost_below_usd: float  # cost of the steps underneath; an estimate when they are shared
    last_failure: LastFailure | None
    first_seen: float
    last_seen: float


class MapEdge(_Model):
    """An arrow: `from_` called `to`. Serialised as `from` (a Python keyword)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from", pattern=r"^st_[0-9a-f]{12}$")
    to: str = Field(pattern=r"^st_[0-9a-f]{12}$")
    calls: int
    failed: int


class Highlights(_Model):
    slowest: str | None
    costliest: str | None
    failing: str | None


class Hidden(_Model):
    steps: int  # cut off by `limit`
    edges: int


class AppMap(_Model):
    app: str
    env: str
    range: Range
    generated_at: float
    state: MapState
    requests: int
    highlights: Highlights
    steps: list[MapStep]
    edges: list[MapEdge]
    hidden: Hidden
    explain_available: bool
