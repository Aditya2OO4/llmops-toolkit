"""Pydantic models for every event in docs/EVENT_CONTRACT.md (v1, frozen)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Num = Annotated[float, Field(allow_inf_nan=False)]
NonNeg = Annotated[float, Field(ge=0, allow_inf_nan=False)]
TraceId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
SpanId = Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]

# PostgreSQL stores a 4-byte int; a rollup adds many of them. Real calls are far below these caps.
MAX_TOKENS = 10_000_000
MAX_RETRIES = 1_000_000
SPAN_KINDS = Literal["http_server", "http_client", "db", "redis", "task", "llm", "internal"]
MAX_ATTRS = 32
MAX_ATTR_STR = 1024
MAX_MSG = 8192


def _check_attrs(v: dict[str, Any]) -> dict[str, Any]:
    if len(v) > MAX_ATTRS:
        raise ValueError(f"at most {MAX_ATTRS} keys")
    for key, val in v.items():
        if isinstance(val, str):
            if len(val) > MAX_ATTR_STR:
                raise ValueError(f"{key}: string longer than {MAX_ATTR_STR}")
        elif not isinstance(val, (int, float, bool)):
            raise ValueError(f"{key}: value must be string, number or bool")
        elif isinstance(val, float) and not math.isfinite(val):
            raise ValueError(f"{key}: non-finite number")
    return v


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    service: Annotated[str, Field(pattern=r"^[a-z0-9._-]{1,64}$")]
    env: Annotated[str, Field(min_length=1, max_length=32)]


class SpanEvent(_Base):
    type: Literal["span"]
    trace_id: TraceId
    span_id: SpanId
    parent_id: SpanId | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    kind: SPAN_KINDS
    start_ts: Num
    duration_ms: NonNeg
    status: Literal["ok", "error"]
    attrs: dict[str, Any] = Field(default_factory=dict)

    _attrs = field_validator("attrs")(_check_attrs)

    @model_validator(mode="after")
    def _http_server_attrs(self) -> SpanEvent:
        if self.kind != "http_server":
            return self
        for key, typ in (("http.route", str), ("http.method", str), ("http.status", int)):
            val = self.attrs.get(key)
            if not isinstance(val, typ) or isinstance(val, bool):
                raise ValueError(f"http_server span needs attrs['{key}'] of type {typ.__name__}")
        return self


class LlmEvent(_Base):
    type: Literal["llm"]
    ts: Num
    trace_id: TraceId
    span_id: SpanId
    provider: Annotated[str, Field(min_length=1, max_length=100)]
    model: Annotated[str, Field(min_length=1, max_length=100)]
    prompt_version: Annotated[str, Field(max_length=64)] | None = None
    input_tokens: Annotated[int, Field(ge=0, le=MAX_TOKENS)]
    output_tokens: Annotated[int, Field(ge=0, le=MAX_TOKENS)]
    cost_usd: NonNeg
    latency_ms: NonNeg
    ttft_ms: NonNeg | None = None
    streaming: bool
    error: Literal["rate_limit", "timeout", "bad_json", "other"] | None = None


class LogEvent(_Base):
    type: Literal["log"]
    ts: Num
    trace_id: TraceId | None = None
    span_id: SpanId | None = None
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    msg: str
    logger: Annotated[str, Field(max_length=200)] = ""
    fields: dict[str, Any] = Field(default_factory=dict)

    _fields = field_validator("fields")(_check_attrs)

    @field_validator("msg")
    @classmethod
    def _truncate(cls, v: str) -> str:
        return v[:MAX_MSG]


class TaskEvent(_Base):
    type: Literal["task"]
    ts: Num
    task: Annotated[str, Field(min_length=1, max_length=200)]
    state: Literal["started", "success", "failure", "retry"]
    duration_ms: NonNeg | None = None
    retries: Annotated[int, Field(ge=0, le=MAX_RETRIES)] = 0
    queue: Annotated[str, Field(max_length=200)] | None = None
    trace_id: TraceId | None = None


class QueueEvent(_Base):
    type: Literal["queue"]
    ts: Num
    queue: Annotated[str, Field(min_length=1, max_length=200)]
    depth: Annotated[int, Field(ge=0)]


class EvalEvent(_Base):
    type: Literal["eval"]
    ts: Num
    run_id: Annotated[str, Field(min_length=1, max_length=64)]
    case_id: Annotated[str, Field(min_length=1, max_length=128)]
    evaluator: Annotated[str, Field(min_length=1, max_length=64)]
    value: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    raw: Num | None = None
    passed: bool
    reason: Annotated[str, Field(max_length=1024)] | None = None
    prompt_version: Annotated[str, Field(min_length=1, max_length=64)]
    mode: Literal["offline", "online"]
    trace_id: TraceId | None = None
    git_sha: Annotated[str, Field(max_length=40)] | None = None


Ms = Annotated[float, Field(ge=0, le=86_400_000, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0, le=100_000)]


class InteractionEvent(_Base):
    """Guard browser timing (docs/GUARD.md 1b, contract v1.1): timing numbers and counts only."""

    type: Literal["interaction"]
    ts: Num
    client: Annotated[str, Field(pattern=r"^c_[0-9a-f]{12}$")] | None = None  # set by the server
    page: Annotated[str, Field(min_length=1, max_length=200)]
    input_mode: Literal["touch", "mouse", "keyboard_only"]
    ms_to_first_action: Ms | None = None
    click_gap_ms_p10: Ms | None = None
    click_gap_ms_median: Ms | None = None
    clicks: Count = 0
    keys: Count = 0
    pages_per_min: Count = 0
    nav_gap_ms_min: Ms | None = None
    form_fill_ms: Ms | None = None
    form_fields: Count = 0
    autofill: bool = False
    pointer_moved_before_click: bool = True
    scrolled_before_click: bool = False
    untrusted_events: Count = 0


Event = SpanEvent | LlmEvent | LogEvent | TaskEvent | QueueEvent | EvalEvent | InteractionEvent
_MODELS: dict[str, type[BaseModel]] = {
    "span": SpanEvent,
    "llm": LlmEvent,
    "log": LogEvent,
    "task": TaskEvent,
    "queue": QueueEvent,
    "eval": EvalEvent,
    "interaction": InteractionEvent,
}


class EventRejected(Exception):
    """`reason` is a bounded metric label; `detail` is shown to the client."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def strip_nul(value: Any) -> Any:
    """Drop NUL characters from every string and key: PostgreSQL refuses them in text and JSONB, and
    one such row would sink the whole batch (review-1 F-002). The rest of the event is kept."""
    if isinstance(value, str):
        return value.replace("\x00", "") if "\x00" in value else value
    if isinstance(value, dict):
        return {strip_nul(k): strip_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [strip_nul(v) for v in value]
    return value


def parse_event(raw: object) -> Event:
    if not isinstance(raw, dict):
        raise EventRejected("not_object", "event must be a JSON object")
    raw = strip_nul(raw)
    etype = raw.get("type")
    model = _MODELS.get(etype) if isinstance(etype, str) else None
    if model is None:
        raise EventRejected("unknown_type", "unknown_type")
    try:
        return model.model_validate(raw)  # type: ignore[return-value]
    except ValidationError as exc:
        parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:3]]
        raise EventRejected("invalid_schema", ("invalid: " + "; ".join(parts))[:300]) from exc
