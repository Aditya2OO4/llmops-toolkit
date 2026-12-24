# UI read API v1 (FROZEN once U0 is approved)

Read-only JSON API consumed by the product UI. The ingest API (`docs/EVENT_CONTRACT.md`) is separate and unchanged.
FastAPI generates OpenAPI from the Pydantic models; `ui/src/api/types.ts` is generated from it
(`npm run gen:api`), and CI fails if the generated file is out of date. UI fixtures are typed with the same
types, so a mock can never drift from the server.

## Conventions
- Base path `/api/v1`. All responses JSON. Times are epoch seconds (float, UTC); the UI formats them locally.
- Money is USD (number). Durations in the API are milliseconds, named `*_ms`. Ratios are 0..1 (`*_ratio`).
- Query params shared by app endpoints: `env` (default: the app's most recently active env),
  `range` in `1h | 6h | 24h | 7d` (default `24h`).
- Percentile-like values come from histogram buckets and carry `"approx": true`.
- Errors: `{"error": {"code": "not_found" | "bad_request" | "unauthorized" | "rate_limited" | "server_error", "message": "plain sentence"}}`.
- Auth: without a password, none: the UI and this API answer only loopback callers unless `LLMOPS_ALLOW_REMOTE_UI=true` (403 otherwise; D4). With a password (`llmops password`, section "Sign-in") every caller, local or not, signs in and sends the session cookie; without it this API answers 401 `unauthorized`. The API never accepts the ingest key.
- Every list endpoint takes `limit` (default 20, max 100) and returns `{"items": [...], "next_cursor": string|null}`.
- Responses are cache-friendly: `Cache-Control: no-store` for summary/insights/setup, `max-age=15` for series.

## Endpoints

| Method and path | Purpose | Screen |
|---|---|---|
| GET `/apps` | apps and environments seen, last event time, state (`ok`/`attention`/`critical`/`silent`) | switcher, redirect logic |
| GET `/setup/status` | server URL, masked API key hint, `events_total`, `first_event_at`, `apps_seen` | Setup |
| GET `/apps/{app}/summary` | verdict, pulse, vitals, top insights, recent changes | Overview |
| GET `/apps/{app}/series?metric=` | time series for one metric (below) | charts |
| GET `/apps/{app}/insights?status=open\|resolved` | findings (shape in `docs/INSIGHTS.md`) | Needs attention |
| POST `/apps/{app}/insights/{id}/snooze` | snooze 24 h (the only write; body-less) | Needs attention |
| GET `/apps/{app}/requests?tab=failed\|slowest\|recent&route=` | request list | Requests |
| GET `/requests/{trace_id}` | the request story | Request story |
| GET `/apps/{app}/ai` | breakdown by model and prompt version, expensive requests | AI usage |
| GET `/apps/{app}/quality/versions` | prompt versions with run counts and scores | Quality |
| GET `/apps/{app}/quality/compare?a=&b=` | per-check before/after, worst cases | Quality |
| GET `/apps/{app}/changes` | prompt version / first-seen-version events for markers | Overview, charts |
| GET `/advanced` | component health and links | Advanced |

`series` metrics: `requests`, `failed_requests`, `typical_ms`, `slow_ms`, `ai_cost_usd`, `ai_tokens`, `quality`.
Returns `{"metric","unit","step_s","points":[[ts, value], ...], "usual": [[ts, low, high], ...]|null, "markers":[{"ts","label"}]}`.

## Key shapes

### GET /apps/{app}/summary
```json
{
  "app": "job-hunter", "env": "prod", "range": "24h", "generated_at": 1760000600.0,
  "verdict": {"level": "attention", "top_insight_id": "ins_01J...", "silent_minutes": null},
  "requests_total": 1240,
  "pulse": {"minutes": [{"ts": 1759997000, "requests": 41, "failed": 0, "slow": false}, "... 60 items ..."],
            "summary": {"normal": 57, "failing": 2, "slow": 1, "silent": 0}},
  "vitals": {
    "reliability": {"ok_ratio": 0.992, "previous_ok_ratio": 0.989, "requests": 1240},
    "speed": {"typical_ms": 800, "slow_ms": 3100, "usual_typical_ms": 700, "usual_slow_ms": 2900, "approx": true},
    "ai_spend": {"cost_usd": 1.42, "per_request_usd": 0.0041, "usual_cost_usd": 1.10, "calls": 1180},
    "quality": {"score": 87, "previous_score": 89, "version": "v4", "previous_version": "v3", "kind": "test_run"}
  },
  "insights": [ /* top 3 open, non-snoozed findings */ ],
  "changes": [{"ts": 1759999000, "kind": "prompt_version", "label": "Prompt version v4 started being used"}]
}
```
`vitals.quality` is `null` when no eval data exists. Every vital has the value plus its comparison so the UI never
computes business logic.

### GET /requests/{trace_id}
```json
{
  "trace_id": "4bf9...", "app": "job-hunter", "env": "prod", "started_at": 1760000000.12,
  "total_ms": 2400, "outcome": "ok", "http": {"method": "POST", "route": "/apply", "status": 200},
  "headline": {"ai_ms": 2100, "ai_share": 0.875, "model": "llama-3.3-70b", "provider": "groq"},
  "ai": {"calls": 1, "input_tokens": 812, "output_tokens": 240, "cost_usd": 0.0004},
  "steps": [{"span_id": "...", "parent_id": null, "offset_ms": 0, "duration_ms": 2400, "kind": "http_server",
             "label": "Your app received the request", "detail": "POST /apply", "status": "ok"}],
  "logs": [{"ts": 1760000001.2, "offset_ms": 1080, "level": "INFO", "message": "scored resume"}],
  "raw": {"spans": [ /* full span events */ ]}
}
```
`label` is the final user-facing text (server maps `kind` through the glossary so the UI and the API agree).

### GET /apps/{app}/quality/compare?a=v3&b=v4
```json
{"a": {"version": "v3", "run_id": "r1", "cases": 40, "kind": "test_run"}, "b": {"version": "v4", "run_id": "r2", "cases": 40, "kind": "test_run"},
 "checks": [{"evaluator": "faithfulness", "label": "Sticks to the sources", "a": 89, "b": 84, "change": -5, "verdict": "worse"}],
 "worse_cases": [{"case_id": "q17", "evaluator": "faithfulness", "a": 100, "b": 25, "input": null, "output": null, "trace_id": null}]}
```
`input`/`output` are `null` unless content capture was on when the run happened. `verdict` is `better|same|worse`;
"same" means within +/- 2 points.

Details (U6): `a` and `b` are optional - the default is `b` = newest version, `a` = the one before it. A version is
represented by its latest test run (offline eval), or by its latest live run if it has no test run. Scores are 0-100
with one decimal; `change` = `b - a` of the rounded scores. `checks` covers evaluators both versions have. `worse_cases`
lists cases (same `case_id` and evaluator in both runs) that dropped by more than 2 points, biggest drop first, at
most 20; live samples never match case by case. `input`/`output` come from the case's first AI call that captured
content. 404 when either version has no scored run, or `a` = `b`.

### GET /apps/{app}/quality/versions
```json
{"app": "job-hunter", "items": [{"version": "v4", "kind": "test_run", "run_id": "r2", "runs": 1, "cases": 40,
  "score": 87.2, "last_run_at": 1760000000}]}
```
Newest first. `score` is the mean of every score of the represented run (the Overview quality vital uses the same).

### GET /apps/{app}/changes?env=&range=
```json
{"app": "job-hunter", "env": "prod", "range": "24h",
 "items": [{"ts": 1759999000, "kind": "prompt_version", "label": "Prompt version v4 started being used"}]}
```
The same list as `summary.changes` and the chart markers: prompt versions first used inside the range.

### GET /advanced
```json
{"version": "0.3.0", "server_url": "http://127.0.0.1:8765",
 "components": [{"name": "database", "state": "ok", "optional": false, "detail": null},
                {"name": "grafana", "state": "not_running", "optional": true, "detail": "ConnectError"}],
 "links": [{"kind": "metrics", "url": "http://127.0.0.1:8765/metrics"}, {"kind": "api_docs", "url": "http://127.0.0.1:8765/docs"}]}
```
Components: `database`, `loki`, `prometheus`, `grafana`; `state` is `ok | down | not_running | not_configured`
(`down` = answered with an error, `not_running` = did not answer, as in the default core stack). A `grafana` link
(`LLMOPS_GRAFANA_PUBLIC_URL`) is listed only while Grafana is `ok`. Checked with a 1.5 s timeout, cached 10 s.

### GET /setup/status
```json
{"server_url": "http://localhost:8765", "api_key_hint": "dev-...me", "events_total": 0, "first_event_at": null,
 "apps_seen": [], "version": "0.3.0"}
```
`api_key` (the full key) is sent only to a loopback caller; any other caller gets `null` plus `api_key_hint` (D4).

## Contract tests (required)
- Each endpoint has a Pydantic response model and a golden JSON example in `docs/ui-api-examples/`.
- A server test loads each example and validates it against the model; a UI test loads the same file as a fixture.
- The `healthy`, `degraded`, `cost-spike`, `quality-regression`, `silent`, `empty` and `error` scenarios exist
  for every endpoint the screens use.

## Guard: the ignore list (G0, owner approved 2026-10-31)
Additive. `{client}` matches `^c_[0-9a-f]{12}$`; `env` defaults to the app's active environment.
- `GET /api/v1/apps/{app}/guard/ignored` -> `{items:[{client, route, created_at}], resolved}`.
- `POST /api/v1/apps/{app}/guard/ignored` body `{client, route?}` -> same shape; `resolved` = open findings closed now.
  `route` empty = ignore the visitor ("Ignore this client"); `route` set = "Mark as expected" on that page only.
- `DELETE /api/v1/apps/{app}/guard/ignored?client=&route=` -> the list after removal; 404 if it was not on the list.
Guard findings use the normal Insight shape (rule ids `GUARD-001..005`); the visitor is the `client` in the evidence link query.

## Guard: alerts (G3, owner approved plan 2026-11-10)
Additive. `env` defaults to the app's active environment. Everything is off until `enabled` is set. Secrets are never returned.
- `GET /api/v1/apps/{app}/alerts` -> `{enabled, scope: "guard"|"all", webhook_set, webhook_hint, webhook_secret_set, emails[], quiet_enabled,
  quiet_start, quiet_end, quiet_allow_action, utc_offset_min, digest_hour, email_available, updated_at}`.
  `webhook_hint` is the host plus the last 4 characters; `email_available` says whether the server has SMTP set up.
- `PUT /api/v1/apps/{app}/alerts` body `{enabled, scope?, webhook_url?, webhook_secret?, emails?, quiet_*?, utc_offset_min?, digest_hour?}` -> the saved
  settings. `webhook_url` / `webhook_secret`: omitted or null = keep, `""` = remove. 400 for a bad email or a webhook address that is not
  http(s) or that points at a private/local address (unless `LLMOPS_NOTIFY_ALLOW_PRIVATE=true`). Turning `enabled` from off to on records
  the moment: only findings first seen after it are ever sent.
- `POST /api/v1/apps/{app}/alerts/test` -> `{results:[{channel, ok, error}]}`; sends a clearly labelled test message to every channel that
  is set up (works while alerts are off); 400 when there is no channel.
- `GET /api/v1/apps/{app}/alerts/log` -> `{items:[{ts, channel: "webhook"|"email", kind: "immediate"|"digest"|"test", ok, error, title}]}`, newest 20.

Webhook body (version 1, JSON, signed with `X-Llmops-Signature: sha256=<hex HMAC of the raw body>` when a secret is set):
`{version, kind, app, env, sent_at, link, items:[{id, rule_id, severity, title, why_it_matters, what_to_check[], how_decided, numbers{}, first_seen}]}`.
Changing this shape needs a `version` bump and tests.

## App map (U-1, owner approved 2026-11-12; docs/APP_MAP.md section 3.3)
Additive. `GET /api/v1/apps/{app}/map?env=&range=&limit=` -> one object (not a list: no `items` / `next_cursor`), model `AppMap`
(`llmops_server/api_ui/models_map.py`), `Cache-Control: max-age=15`. `limit` = most important steps to return (default 60, 1..150);
a bad `range` or `limit` answers 400 `bad_request`.
- `state`: `ok` | `learning` (fewer than 20 requests in the range, or the first event is under 10 minutes old) | `empty` (no events).
- `steps[]`: `id` (`st_` + 12 hex), `kind` (a span kind), `title` and `kind_label` (final user-facing text; the kind sentences are the
  request story's), `detail`, `entry` (work starts here), `code` (`{function, file, line, seen_at}` or null: old SDK, `db`, `http_client`),
  `calls`, `failed`, `failed_ratio`, `typical_ms`, `approx`, `time_share` (own time / all own time, 0..1), `cost_usd`, `cost_below_usd`
  (an estimate when steps underneath are shared), `last_failure` (`{ts, trace_id|null, error_type|null}`), `first_seen`, `last_seen`.
  Every number has a `previous_*` twin for the same-length period before (null when there is none), so the UI computes no business logic.
- `edges[]`: `{from, to, calls, failed}` (an arrow: `from` called `to`; never from a step to itself).
- `highlights` (`slowest`, `costliest`, `failing`: a step id or null), `hidden` (`steps`, `edges` cut by `limit`; a failing step is
  never cut), `explain_available` (always false until the optional A7).
- Second additive change (A6 only): `StoryStep` in `GET /requests/{trace_id}` gains an optional `step_id`.
- Contract tests: Pydantic model, a `maps` key in every golden file of `docs/ui-api-examples/` (all but `error`), OpenAPI re-exported,
  `tests/test_ui_map_contract.py`. A0 serves `state: "empty"` for every app; A2/A3 fill it.

## Code map (U-2, owner approved 2026-12-20; docs/APP_MAP.md Part 2)
Additive. `GET /api/v1/apps/{app}/code-map?env=&range=&dir=` -> one object, model `CodeMapAnswer`
(`llmops_server/api_ui/models_code_map.py`), `Cache-Control: max-age=15`. Same sign-in rules as every `/api/v1` route.
- `state`: `off` (`LLMOPS_CODE_MAP_ROOT` not set, the default; `map` is null) | `unreadable` (set, but the folder is missing or cannot
  be opened; `map` is null) | `ok`.
- `dir` (optional): a folder inside the root, written `a/b`. Anything with `..`, `.`, an empty part, a leading `/`, a drive (`:`) or a
  backslash, or that resolves (through a link) outside the root, answers 400 `bad_request`. A folder that does not exist answers 400.
- `map`: the code map JSON, `schema_version` 1, exactly what `llmops map scan` prints (JSON Schema: `docs/code-map.schema.json`):
  `root`, `nodes[]`, `edges[]` (`{from, to, type}`, type `calls` | `enqueues` | `uses`), `warnings[]` (`{file, message}`), `stats`.
  Each node carries `runtime` here (null in the CLI): `{status, reason, step_id, calls, failed, failed_ratio, typical_ms, slow_ms,
  cost_usd, input_tokens, output_tokens}`, `status` `seen` | `never_seen` | `not_tracked` | `no_data` | `not_joinable`, `reason`
  `no_identity` | `ambiguous` | `not_wrapped` | `kind_missing` | `no_app_data` | null. Rules: docs/APP_MAP.md Part 2.
- `unmapped[]`: `{step_id, kind, title, calls, reason}` for steps of kind `http_server`, `task` or `llm` that ran in the range but
  match no part of the code (`not_found`) or more than one (`ambiguous`).
- Contract tests: Pydantic model, an optional `code_maps` key in the golden files (`healthy` has one), OpenAPI re-exported,
  `tests/test_codemap_api.py`.

## Setup status additions (G1)
`GET /api/v1/setup/status` also returns `beacon_key` (public key for `guard.js`; null when the beacon is off: no API key, or `LLMOPS_BEACON_KEY` unset, too short or equal to the API key) and `interactions_total` (click-timing reports received).

## Sign-in (0.2.0, owner approved 2026-12-15)

One shared password per server. `llmops password` writes only its scrypt hash to `.env` as
`LLMOPS_UI_PASSWORD_HASH` (`--print` shows the line, `--off` removes it). With it set, every caller signs in,
including the server's own computer; without it nothing changes (loopback only, above).

| Method and path | Purpose |
|---|---|
| GET `/auth/status` | `{"required": bool, "signed_in": bool}`; `signed_in` is true when no password is set |
| POST `/auth/login` | body `{"password": string}`; 204 and the `llmops_session` cookie; 401 wrong password; 429 `rate_limited` with `Retry-After: 60` after 5 failed tries from one address (30 in total) within a minute; 400 when the server has no password |
| POST `/auth/logout` | 204; the cookie is removed |

- The cookie is signed (HMAC keyed by the password hash), `HttpOnly`, `SameSite=Lax`, `Secure` over https, and
  lasts `LLMOPS_UI_SESSION_HOURS` (default 168). Changing the password signs everyone out.
- Without a session: `/api/v1/*` answers 401 `unauthorized`; the trace page and the API docs redirect (303) to
  `/login?next=<path>`; `/metrics` and `/openapi.json` answer 401. The built UI files (page shell, scripts,
  styles) load without one so the Login screen can show; they hold no data.
- Unchanged: ingest and `/v1/services` (API key), `/healthz`, `/guard.js`.
- Signed in, `/setup/status` returns the full `api_key` to any caller (owner decision); without a password only
  loopback callers get it.
- A non-loopback bind (`llmops server --host 0.0.0.0`) is allowed once a password is set.
