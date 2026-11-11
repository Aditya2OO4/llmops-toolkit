# Build phases (numbering matches ARCHITECTURE.md Section 12)

Rule for every phase: the **acceptance check is automated, runs in GitHub
Actions, and prints evidence in the log.** A phase is not done on "it works on
my machine". Every phase also re-runs all earlier gates.

MVP cut = phases 0-4, 6, 8, 10. Phases 5, 7, 9, 12-14 are the differentiators.

---
## Phase 0 - Skeleton
**Build:** installable package (`pyproject.toml`, extras: `dev`, `cli`, `server`, `eval`),
`llmops_toolkit/{__init__,config}.py`, `llmops_server/` and `cli/` packages (now `llmops_cli/`, review-1 F-008),
`.env.example`, ruff + pytest config, CI workflow, `docs/quickstart.md`.
`init()` never raises; on invalid config it logs ONE warning and falls back to defaults.
**Acceptance (CI job `unit`):** `pip install -e ".[dev,cli,server,eval]"` works on Python 3.10/3.11/3.12;
`ruff check`, `ruff format --check`, `pytest` all green; `llmops version` prints a version.

## Phase 1 - Stack in a box
**Build:** `docker/docker-compose.yml` with `postgres`, `prometheus`, `loki`, `grafana`, `llmops-server`
(stub FastAPI: `/healthz`, `/metrics` with `llmops_server_up`). Pinned image tags, healthcheck on
every service (verified to exist inside the image), one network, named volumes for data,
Postgres password from `.env` via `${LLMOPS_POSTGRES_PASSWORD:?...}`. Grafana datasources
provisioned as code: Prometheus, Loki, PostgreSQL. `llmops up` / `llmops down` implemented.
**Acceptance (CI job `stack`, script `scripts/ci_stack_check.py`):** `docker compose up -d --wait`;
all services healthy; `/healthz` 200; Prometheus targets API shows `llmops-server` UP;
for EACH Grafana datasource uid, `/api/datasources/uid/<uid>/health` returns OK;
on failure upload `docker compose logs` as an artifact; on success print a summary table.

## Phase 2 - Contract + ingest
**Build:** `llmops_server/schemas.py` (Pydantic models for every event in EVENT_CONTRACT.md),
`POST /v1/ingest` (auth, gzip, size limits, per-event validation, 202 with accepted/rejected),
SQLAlchemy models + first Alembic migration (spans, llm_calls, tasks, eval_runs, eval_scores),
batched Postgres writer (background), Loki push for logs, in-process Prometheus metrics per METRICS.md.
**Acceptance (CI `unit` + `stack`):** unit tests for each event type (valid + invalid), auth 401, 413, 400;
stack check POSTs one sample of every event type then asserts: rows exist in Postgres,
`/metrics` contains `llm_tokens_total` and `http_requests_total`, a log line is queryable in Loki,
`llmops_events_rejected_total` increments on a bad event.

## Phase 3 - SDK core
**Build:** `llmops_toolkit/{context,buffer,transport}.py`: `contextvars` trace/span ids, bounded
queue (default 10,000), background batcher (flush every 1 s or 200 events), gzip, retry with backoff
on 429/5xx, drop-oldest on overflow, `span()` context manager, `init()` wiring.
**Acceptance (CI `unit` + `stack`):** tests prove (a) the app keeps working and no exception escapes
when the server is down, (b) the queue never exceeds its cap, (c) trace ids propagate across asyncio
tasks, (d) shutdown flushes. Stack check: a demo script sends events via the SDK and they appear in Postgres.

## Phase 4 - FastAPI + logs + first dashboards
**Build:** ASGI middleware (`instrument_fastapi`), logging handler -> `log` events carrying trace_id,
provisioned Grafana dashboards **Overview** and **Backend** (JSON in `docker/grafana/dashboards/`, `service`
and `env` variables).
**Acceptance:** demo app requests produce metric + log + span sharing one trace_id; Grafana API shows
both dashboards loaded and a Prometheus query for `http_requests_total{service="demo"}` returns data.

## Phase 5 - Celery + infra spans
**Build:** `instrument_celery` (signals, trace propagation through task headers), Redis queue-depth poller
(every 10 s), httpx and SQLAlchemy instrumentors.
**Acceptance:** compose adds `redis` + a demo worker; one trace contains http_server -> task -> db spans;
`celery_queue_depth` and `celery_task_duration_seconds` have data.

## Phase 6 - LLM layer
**Build:** `track_llm` (sync, async, streaming), `pricing.py` with a JSON price table, `llm` events + child
span, LLM dashboard. One OpenAI-compatible code path; groq/gemini/openai differ only by config.
**Acceptance:** demo app uses a **fake local LLM server** (no real API keys in CI) returning usage; assert
tokens, cost, latency, TTFT (streaming) and error types (429 -> rate_limit, timeout) land in metrics.

## Phase 7 - Trace page
**Build:** `GET /ui/traces/{trace_id}` (Jinja2): span waterfall + attached logs + LLM calls; Grafana data
links from log lines and slow-trace table.
**Acceptance:** CI fetches the page for a known trace_id and asserts spans, logs and an LLM call appear in the HTML.

## Phase 8 - Eval core
**Build:** `llmops_toolkit/eval/` dataset loader (YAML), deterministic evaluators (valid_json,
citation_present, keyword_match, deny_list, latency_budget, schema_match), runner, report, results sent as
`eval` events, `llmops eval run`.
**Acceptance:** CI runs `llmops eval run evals/example/...` against the demo pipeline; rows in `eval_scores`;
report printed with per-evaluator means.

## Phase 9 - Judge + RAG evals + regression gate
**Build:** LLM-as-judge (faithfulness, relevance; rubric version + judge model + prompt hash stored),
retrieval evaluators (recall_at_k, context_precision), `llmops eval compare`, non-zero exit when a mean
drops more than the threshold versus the baseline run.
**Acceptance:** CI runs a baseline eval, then a deliberately degraded prompt, and asserts the gate FAILS
(job step expects exit code != 0 and passes only if it did). Judge calls use the fake local LLM in CI.

## Phase 10 - Eval -> dashboard
**Build:** Evals dashboard: score trend per evaluator and `prompt_version`, pass rate, regressions table,
worst cases (Postgres query).
**Acceptance:** after two eval runs with different prompt versions, Prometheus returns both series and the
dashboard JSON loads.

## Phase 11 - CLI
**Build:** `llmops init` (detect framework, print snippet + env), `doctor`, `demo`, `eval run|compare`,
`up|down`.
**Acceptance:** CI starts from a clean checkout, runs `llmops up`, `llmops demo`, `llmops doctor` and expects
exit 0 and a populated dashboard query.

## Phase 12 - Online eval
**Build:** sampled live scoring (`LLMOPS_ONLINE_EVAL_SAMPLE`), off the request path, scores tied to trace_id.
**Acceptance:** with sample=1.0 in CI, live requests produce `eval` events with mode=online and a request-path
latency test shows no measurable added latency (< 3% or < 5 ms).

## Phase 13 - Prove generality
**Build:** wire the toolkit into the owner's two real projects (job-hunter-pipeline, Multi-Agent Research
Assistant) or two independent demo apps if repo access is unavailable.
**Acceptance:** CI starts two differently named services and asserts both appear in `GET /v1/services` and in
Prometheus with distinct `service` labels, with no infra change between them.

## Phase 14 - Prod story
**Build:** TLS reverse proxy (Caddy) + API key, prod compose, `docs/prod-deploy.md`, alert rules (error spike,
cost spike, score drop), Postgres/Grafana not publicly exposed, retention job.
**Acceptance:** CI starts the prod compose, asserts ingest without a key is 401, Prometheus/Postgres ports are
not published, and alert rules load without errors.

## Phase 15 - Polish
**Build:** README with GIF and screenshots, `docs/why-not-otel.md`, PyPI packaging, license, changelog.
**Acceptance:** `python -m build` succeeds, `twine check` passes, a fresh venv install runs `llmops version`.

## Amendments (2026-10-18, UI track) - additive; they never remove working code
- Phase 1 compose: unchanged until U7, which introduces profiles (core / advanced) behind CI that tests both modes.
- Phase 2 ingest: ingest contract unchanged. U0 adds rollup tables (with backfill) and a Postgres copy of logs, written in the same batched write.
- Phases 4 and 10 Grafana dashboards: leave as built; no further polish. The product UI is the primary view; Grafana is linked from Advanced.
- Phase 7 trace page: stays as built. U4 builds the product's request story and `GET /api/v1/requests/{trace_id}`; U7 asks the owner whether to retire the old page.
- Phases 11, 14, 15 (if not yet built): CLI also gets `llmops backfill` (U0) and `llmops up --advanced` (U7); Phase 14 covers UI auth (`LLMOPS_UI_AUTH=password`, **Not built** (alpha, owner decision D4, 2026-11-11));
  the published Docker image includes the UI build.
- Build order across backend and UI phases: `docs/UI_PHASES.md` Section 1.
