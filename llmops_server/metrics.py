"""Prometheus metrics computed in-process from ingested events (docs/METRICS.md)."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

from llmops_server.metrics_eval import observe_eval
from llmops_server.registry import REGISTRY, cap, clean_method, clean_route, status_class
from llmops_server.schemas import EvalEvent, Event, LlmEvent, QueueEvent, SpanEvent, TaskEvent

_SE = ["service", "env"]
_HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)
_LLM_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 60)
_LLM = _SE + ["provider", "model"]

http_requests_total = Counter(
    "http_requests_total",
    "HTTP requests.",
    _SE + ["route", "method", "status_class"],
    registry=REGISTRY,
)
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration.",
    _SE + ["route", "method"],
    buckets=_HTTP_BUCKETS,
    registry=REGISTRY,
)
llm_requests_total = Counter(
    "llm_requests_total", "LLM requests.", _LLM + ["status"], registry=REGISTRY
)
llm_tokens_total = Counter(
    "llm_tokens_total", "LLM tokens.", _LLM + ["direction"], registry=REGISTRY
)
llm_cost_usd_total = Counter("llm_cost_usd_total", "LLM cost in USD.", _LLM, registry=REGISTRY)
llm_latency_seconds = Histogram(
    "llm_latency_seconds", "LLM latency.", _LLM, buckets=_LLM_BUCKETS, registry=REGISTRY
)
llm_errors_total = Counter(
    "llm_errors_total", "LLM errors.", _LLM + ["error_type"], registry=REGISTRY
)
celery_task_total = Counter(
    "celery_task_total", "Celery tasks.", _SE + ["task", "state"], registry=REGISTRY
)
celery_task_duration_seconds = Histogram(
    "celery_task_duration_seconds",
    "Celery task duration.",
    _SE + ["task"],
    buckets=_HTTP_BUCKETS,
    registry=REGISTRY,
)
celery_queue_depth = Gauge(
    "celery_queue_depth", "Celery queue depth.", _SE + ["queue"], registry=REGISTRY
)
events_ingested_total = Counter(
    "llmops_events_ingested_total", "Accepted events.", ["type"], registry=REGISTRY
)
events_rejected_total = Counter(
    "llmops_events_rejected_total", "Rejected events.", ["reason"], registry=REGISTRY
)
rows_dropped_total = Counter(
    "llmops_rows_dropped_total",
    "Accepted rows that were not stored or pushed.",
    ["worker", "reason"],
    registry=REGISTRY,
)
queue_depth = Gauge(
    "llmops_queue_depth",
    "Rows waiting in a background worker queue.",
    ["worker"],
    registry=REGISTRY,
)
batches_deduplicated_total = Counter(
    "llmops_batches_deduplicated_total",
    "Resent batches accepted without storing them again.",
    registry=REGISTRY,
)
server_up = Gauge("llmops_server_up", "Always 1 while the server runs.", registry=REGISTRY)
server_up.set(1)


def _span(e: SpanEvent) -> None:
    if e.kind != "http_server":
        return
    route = cap(e.service, "route", clean_route(e.attrs["http.route"]), 200)
    method = clean_method(e.attrs["http.method"])
    cls = status_class(e.attrs["http.status"])
    http_requests_total.labels(e.service, e.env, route, method, cls).inc()
    http_request_duration_seconds.labels(e.service, e.env, route, method).observe(
        e.duration_ms / 1000
    )


def _llm(e: LlmEvent) -> None:
    provider = cap(e.service, "provider", e.provider, 100)
    model = cap(e.service, "model", e.model, 100)
    base = (e.service, e.env, provider, model)
    llm_requests_total.labels(*base, "error" if e.error else "ok").inc()
    llm_tokens_total.labels(*base, "input").inc(e.input_tokens)
    llm_tokens_total.labels(*base, "output").inc(e.output_tokens)
    llm_cost_usd_total.labels(*base).inc(e.cost_usd)
    llm_latency_seconds.labels(*base).observe(e.latency_ms / 1000)
    if e.error:
        llm_errors_total.labels(*base, e.error).inc()


def _task(e: TaskEvent) -> None:
    task = cap(e.service, "task", e.task, 200)
    celery_task_total.labels(e.service, e.env, task, e.state).inc()
    if e.state in ("success", "failure") and e.duration_ms is not None:
        celery_task_duration_seconds.labels(e.service, e.env, task).observe(e.duration_ms / 1000)


def _queue(e: QueueEvent) -> None:
    celery_queue_depth.labels(e.service, e.env, cap(e.service, "queue", e.queue, 100)).set(e.depth)


def observe(e: Event) -> None:
    """Update metrics for one accepted event. Called from the single event-loop thread."""
    events_ingested_total.labels(e.type).inc()
    if isinstance(e, SpanEvent):
        _span(e)
    elif isinstance(e, LlmEvent):
        _llm(e)
    elif isinstance(e, TaskEvent):
        _task(e)
    elif isinstance(e, QueueEvent):
        _queue(e)
    elif isinstance(e, EvalEvent):
        observe_eval(e)
