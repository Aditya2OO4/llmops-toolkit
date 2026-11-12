"""Route accepted events to metrics, PostgreSQL rows and Loki."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from llmops_server import metrics
from llmops_server.db import DbWriter, Row
from llmops_server.loki import LokiClient
from llmops_server.schemas import (
    EvalEvent,
    Event,
    InteractionEvent,
    LlmEvent,
    LogEvent,
    SpanEvent,
    TaskEvent,
)

# A client clock further ahead than this is clamped: retention could never purge such rows.
MAX_FUTURE_S = 300


def _dt(ts: float) -> datetime:
    try:
        return datetime.fromtimestamp(min(ts, time.time() + MAX_FUTURE_S), tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return datetime.fromtimestamp(time.time(), tz=timezone.utc)


def _interaction_row(e: InteractionEvent) -> dict:
    row = e.model_dump(exclude={"type"})
    row["ts"] = _dt(e.ts)
    row["client"] = e.client or "c_000000000000"
    return row


def to_rows(e: Event) -> list[Row]:
    """Rows for PostgreSQL. Every column is always present (executemany needs equal keys)."""
    if isinstance(e, SpanEvent):
        return [
            (
                "spans",
                {
                    "trace_id": e.trace_id,
                    "span_id": e.span_id,
                    "parent_id": e.parent_id,
                    "service": e.service,
                    "env": e.env,
                    "name": e.name,
                    "kind": e.kind,
                    "start_ts": _dt(e.start_ts),
                    "duration_ms": e.duration_ms,
                    "status": e.status,
                    "attrs": e.attrs,
                },
            )
        ]
    if isinstance(e, LlmEvent):
        return [
            (
                "llm_calls",
                {
                    "trace_id": e.trace_id,
                    "span_id": e.span_id,
                    "service": e.service,
                    "env": e.env,
                    "provider": e.provider,
                    "model": e.model,
                    "prompt_version": e.prompt_version,
                    "input_tokens": e.input_tokens,
                    "output_tokens": e.output_tokens,
                    "cost_usd": e.cost_usd,
                    "latency_ms": e.latency_ms,
                    "ttft_ms": e.ttft_ms,
                    "streaming": e.streaming,
                    "error": e.error,
                    "ts": _dt(e.ts),
                },
            )
        ]
    if isinstance(e, TaskEvent):
        return [
            (
                "tasks",
                {
                    "service": e.service,
                    "env": e.env,
                    "task": e.task,
                    "state": e.state,
                    "duration_ms": e.duration_ms,
                    "retries": e.retries,
                    "queue": e.queue,
                    "trace_id": e.trace_id,
                    "ts": _dt(e.ts),
                },
            )
        ]
    if isinstance(e, EvalEvent):
        return [
            (
                "eval_runs",
                {
                    "run_id": e.run_id,
                    "service": e.service,
                    "env": e.env,
                    "prompt_version": e.prompt_version,
                    "git_sha": e.git_sha,
                    "mode": e.mode,
                    "started_at": _dt(e.ts),
                },
            ),
            (
                "eval_scores",
                {
                    "service": e.service,  # not a column: the rollup needs it (db.py drops it)
                    "env": e.env,
                    "run_id": e.run_id,
                    "case_id": e.case_id,
                    "evaluator": e.evaluator,
                    "value": e.value,
                    "raw": e.raw,
                    "passed": e.passed,
                    "reason": e.reason,
                    "trace_id": e.trace_id,
                    "ts": _dt(e.ts),
                },
            ),
        ]
    if isinstance(e, LogEvent):  # Postgres copy for the product UI; the Loki push is unchanged
        return [
            (
                "logs",
                {
                    "ts": _dt(e.ts),
                    "service": e.service,
                    "env": e.env,
                    "level": e.level,
                    "trace_id": e.trace_id,
                    "span_id": e.span_id,
                    "logger": e.logger,
                    "msg": e.msg,
                    "fields": e.fields,
                },
            )
        ]
    if isinstance(e, InteractionEvent):
        return [("interactions", _interaction_row(e))]
    return []  # queue -> metrics only


def route(events: list[Event], writer: DbWriter, loki: LokiClient) -> None:
    for e in events:
        metrics.observe(e)
        for row in to_rows(e):
            writer.submit(row)
        if isinstance(e, LogEvent):
            loki.submit(e)
