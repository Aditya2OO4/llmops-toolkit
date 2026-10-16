# DECISIONS

## Log
Format: `date - phase - decision - reason`

- 2026-10-16 - pre-0 - No OpenTelemetry; own SDK + ingest server on Prometheus/Loki/PostgreSQL/Grafana - owner decision; docs state the stack openly.
- 2026-10-16 - pre-0 - GitHub Actions is the acceptance gate; owner does not run the stack locally - owner decision.
- 2026-10-16 - pre-0 - Server post-202 work uses in-process background tasks for v1 - single process meets the 2,000 events/s target; scaling deferred.
- 2026-10-16 - pre-0 - SQLite allowed only as a dev fallback behind the same SQLAlchemy URL - zero-setup local tests.
- 2026-10-16 - pre-0 - `track_llm` uses one OpenAI-compatible code path; groq/gemini/openai differ by config - less code.
- 2026-10-16 - pre-0 - CI uses a fake local OpenAI-compatible LLM server, never real keys - reproducible and free.

- 2026-10-16 - 0 - Version 0.1.0.dev0 from package metadata; `init()` fallback uses `Settings.model_construct()` (defaults, no validation) - guarantees no raise.
- 2026-10-16 - 0 - Repo root is llmops-toolkit/ (not the parent folder) - ci.yml checks pyproject.toml at root.
- 2026-10-16 - 0 - ci.yml: replaced job-level hashFiles() (invalid in GitHub Actions) with a `detect` job - workflow was rejected as invalid.
- 2026-10-16 - 1 - Host ports are env-configurable (LLMOPS_*_PORT) and bound to 127.0.0.1 - port 5432 was blocked on the dev machine.
- 2026-10-16 - 1 - ci_stack_check.py defaults to 127.0.0.1 and loads .env itself - a local node process on [::]:3000 shadowed `localhost`; CI step does not export .env.
- 2026-10-16 - 1 - Healthchecks use wget (busybox) for loki/prometheus/grafana and pg_isready for postgres - all verified healthy locally; server uses python urllib.
- 2026-10-16 - 2 - Schemas use pydantic strict mode and reject NaN/inf floats - NaN would corrupt Prometheus counters.
- 2026-10-16 - 2 - Raw-path detection for `http.route`: no leading "/", contains "?", or a segment that is all digits / 16+ hex / UUID -> label `unknown`. Heuristic; a template like `/v2` is fine.
- 2026-10-16 - 2 - Cardinality caps beyond METRICS.md (route 200, model 100): provider/evaluator/prompt_version/queue 100, task 200, per service, extras -> `other`. Same rule, extended to the other free-text labels.
- 2026-10-16 - 2 - Duplicate rows (SDK retries) are ignored via ON CONFLICT DO NOTHING: spans PK (trace_id, span_id), eval_scores unique (run_id, case_id, evaluator). llm_calls/tasks have no natural key, so a retry could double-count them in Postgres (not in metrics, which are only updated on accepted requests).
- 2026-10-16 - 2 - 429 is returned when the DB or Loki queue is >= 90% full; if the queue fills mid-request, rows are dropped silently (SDK already treats the server as best-effort).
- 2026-10-16 - 2 - Server runs `alembic upgrade head` on startup (waits up to 60 s for the DB, then exits so compose --wait fails loudly).
- 2026-10-16 - 2 - `psql` via `docker compose exec` in ci_stack_check.py to verify rows - keeps the script httpx-only.
- 2026-10-16 - 3 - Owner kept the route heuristic as is (option 1) - cheap, 200-route cap bounds the rest.
- 2026-10-16 - 3 - Public SDK API unchanged (init, span now; others later). Flush/shutdown are internal (`llmops_toolkit._runtime`) and run via atexit - API stays tiny.
- 2026-10-16 - 3 - `LLMOPS_QUEUE_MAX` setting added (default 10000, the PHASES value). Empty `LLMOPS_URL` disables sending.
- 2026-10-16 - 3 - httpx is imported lazily in the transport thread - keeps init() under the 50 ms FR1 budget.
- 2026-10-16 - 3 - Retry policy: 429/5xx/connection errors retried up to 3 times (0.5 s, 1 s, 2 s backoff), other 4xx dropped without retry; on shutdown no retries/sleeps. Failures log one warning per kind per process (no log spam).
- 2026-10-16 - 3 - `span()` marks the span `error` and records `attrs["error.type"]` on any exception, then re-raises it untouched.

## Deviations from ARCHITECTURE.md / contracts
- Additive columns beyond ARCHITECTURE 5.8 (not contract changes): `env` on llm_calls/tasks/eval_runs; `streaming` on llm_calls; `queue` on tasks; `raw`, `ts` and a surrogate `id` on eval_scores. Needed to filter by env and store contract fields.
- `queue` events are metrics-only (no table), as in ARCHITECTURE 5.3.

## Open questions for the owner
(none yet)

## Ideas (not in scope, do not build)
(none yet)
