# Metrics contract (FROZEN)

Exposed by `llmops-server` at `GET /metrics` (Prometheus text format),
computed in-process from ingested events. Prometheus scrapes only this endpoint.

Every metric carries `service` and `env` labels unless noted. Never add
trace_id, user text, raw URL paths or any other unbounded value as a label.

The product UI does NOT read these metrics (it reads PostgreSQL rollups, see `docs/UI_ARCHITECTURE.md`). This endpoint feeds Grafana and external Prometheus users.

| Metric | Type | Extra labels | Derived from |
|---|---|---|---|
| http_requests_total | counter | route, method, status_class (2xx/3xx/4xx/5xx) | span kind=http_server |
| http_request_duration_seconds | histogram | route, method | span kind=http_server |
| llm_requests_total | counter | provider, model, status (ok/error) | llm |
| llm_tokens_total | counter | provider, model, direction (input/output) | llm |
| llm_cost_usd_total | counter | provider, model | llm |
| llm_latency_seconds | histogram | provider, model | llm |
| llm_errors_total | counter | provider, model, error_type | llm with error set |
| celery_task_total | counter | task, state | task |
| celery_task_duration_seconds | histogram | task | task success/failure |
| celery_queue_depth | gauge | queue | queue |
| llmops_eval_score | gauge | evaluator, prompt_version, mode | eval: mean `value` of the latest run (offline) or rolling 15-minute window (online) |
| llmops_eval_pass_rate | gauge | evaluator, prompt_version, mode | eval: share of `passed=true`, same window |
| llmops_events_ingested_total | counter | type (no service/env) | all accepted events |
| llmops_events_rejected_total | counter | reason (no service/env) | rejected events |
| llmops_rows_dropped_total | counter | worker (`db-writer`, `loki-push`), reason (`queue_full`, `data_error`, `error`, `shutdown`) | accepted rows that were not stored or pushed (B3 F-002/F-007) |
| llmops_queue_depth | gauge | worker | rows waiting in a background queue (B3 F-020) |
| llmops_batches_deduplicated_total | counter | none | resent batches accepted without storing them again (B3 F-011) |
| llmops_server_up | gauge | none | always 1 |

Buckets (seconds)
- HTTP and Celery histograms: `0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30`
- `llm_latency_seconds`: `0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 60`

Rules
- Counters are monotonic for the life of the server process (single module-level registry).
- `route` must be a template. If an event arrives with a raw path, the server
  replaces it with `unknown` rather than creating a new label value.
- Cap label cardinality: at most 200 distinct `route` values and 100 distinct
  `model` values per service; extras collapse into `other`.
- Metric renames need a version bump and an updated Grafana dashboard in the same change.
