# Event contract v1 (FROZEN)

Endpoint: `POST /v1/ingest`

Headers: `Authorization: Bearer <LLMOPS_API_KEY>` (required),
`Content-Type: application/json`, optional `Content-Encoding: gzip`,
optional `X-LLMOps-SDK: python/<version>`.

Body: a JSON **array** of events (max 500 events, max 1 MB after decompression).

| Code | Meaning |
|---|---|
| 202 | accepted. Body `{"accepted": N, "rejected": M, "errors": [{"index": i, "reason": "..."}]}`. Invalid events are rejected individually; valid ones are kept. |
| 400 | body is not a decodable JSON array |
| 401 | missing or wrong API key |
| 413 | more than 500 events or body over 1 MB |
| 429 | server overloaded; the SDK backs off, then drops |

Unknown fields are ignored. Unknown `type` is rejected with reason `unknown_type`.
All timestamps are epoch **seconds** (float, UTC). All durations in events are **milliseconds**.
Ids: `trace_id` = 32 lowercase hex chars; `span_id` / `parent_id` = 16 lowercase hex chars.

## Common fields (every event)
| Field | Type | Rules |
|---|---|---|
| type | string | one of: span, llm, log, task, queue, eval |
| service | string | 1-64 chars, `[a-z0-9._-]` |
| env | string | 1-32 chars (local, dev, staging, prod, ...) |

`ts` (float) is required on every type except `span`, which uses `start_ts`.

## span
`trace_id`, `span_id`, `parent_id` (nullable), `name` (<=200), `kind` in
{http_server, http_client, db, redis, task, llm, internal}, `start_ts`,
`duration_ms` (>=0), `status` in {ok, error}, `attrs` (object, <=32 keys,
values: string <=1024 | number | bool).

```json
{"type":"span","service":"job-hunter","env":"local","trace_id":"4bf92f3577b34da6a3ce929d0e0e4736",
 "span_id":"00f067aa0ba902b7","parent_id":null,"name":"POST /apply","kind":"http_server",
 "start_ts":1760000000.12,"duration_ms":412.5,"status":"ok",
 "attrs":{"http.route":"/apply","http.method":"POST","http.status":200}}
```

For `kind=http_server`, `attrs` MUST include `http.route` (the route TEMPLATE,
e.g. `/items/{id}`, never the raw path), `http.method`, `http.status`. The
server derives the `route`, `method` and `status_class` metric labels from them.

## llm
`ts`, `trace_id`, `span_id`, `provider` (groq, gemini, openai, ...), `model`,
`prompt_version` (nullable), `input_tokens` (int >=0), `output_tokens` (int >=0),
`cost_usd` (float >=0), `latency_ms`, `ttft_ms` (nullable), `streaming` (bool),
`error` (nullable: rate_limit | timeout | bad_json | other).

Prompt and response text never appear in this event. If
`LLMOPS_CAPTURE_CONTENT=true`, content goes into the matching span's `attrs`
as `llm.prompt` / `llm.response` (each truncated to 4 KB).

```json
{"type":"llm","service":"job-hunter","env":"local","ts":1760000000.5,
 "trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","span_id":"b7ad6b7169203331",
 "provider":"groq","model":"llama-3.3-70b","prompt_version":"v3",
 "input_tokens":812,"output_tokens":240,"cost_usd":0.00041,
 "latency_ms":930,"ttft_ms":210,"streaming":true,"error":null}
```

## log
`ts`, `trace_id` (nullable), `span_id` (nullable), `level` in
{DEBUG, INFO, WARNING, ERROR, CRITICAL}, `msg` (truncated to 8 KB), `logger`,
`fields` (object, same limits as span attrs).

## task (Celery)
`ts`, `task` (name), `state` in {started, success, failure, retry},
`duration_ms` (nullable; set on success/failure), `retries` (int), `queue`
(nullable), `trace_id` (nullable).

## queue
`ts`, `queue` (name), `depth` (int >=0).

## eval
`ts`, `run_id` (<=64), `case_id` (<=128), `evaluator` (<=64), `value` (float,
**normalised 0..1**; judge 1-5 scores map to (x-1)/4), `raw` (nullable float,
the original score), `passed` (bool), `reason` (nullable, <=1024),
`prompt_version` (<=64), `mode` in {offline, online}, `trace_id` (nullable),
`git_sha` (nullable, <=40).

The server creates the `eval_runs` row when it sees a new `run_id`.

## Versioning
A breaking change means a new path `/v2/ingest`, with `/v1` kept working for at
least one phase. Every schema change needs: this file updated, Pydantic models
updated, tests updated, and owner approval.
