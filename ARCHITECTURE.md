# llmops-toolkit — Architecture (v2: own SDK + ingest server, no OpenTelemetry)

> Audience: humans AND AI coding agents. This file is the source of truth for
> the DESIGN. Exact contracts and per-phase checks live in `docs/`:
> `docs/EVENT_CONTRACT.md` (wire format) and `docs/METRICS.md` (metric names)
> win over any example in this file; `docs/PHASES.md` is the detailed build
> plan and `docs/CI_GATES.md` says how every phase is proven in GitHub Actions.
> Start at `CLAUDE.md`. Rules for AI agents live in `AGENTS.md`.

---

## 1. What this is

`llmops-toolkit` is a **one-command monitoring + evaluation stack for
LLM-powered backends**. Add 2 lines to a Python app, run `llmops up`, and open
one Grafana dashboard showing:

- backend health: request rate, latency, errors, Celery queues
- backend **logs** (searchable, linked to the request that produced them)
- **traces**: where time went inside one request (HTTP -> Celery -> DB -> LLM)
- **LLM usage**: tokens, cost, latency, errors, model, prompt version
- **output quality**: eval scores over time, per prompt version

Works for an app on localhost today and the same app in production tomorrow by
changing one URL.

## 2. Positioning (be honest, it helps in interviews)

We write our **own SDK, own wire format and own ingest server**, and store
data in proven open-source tools: **Prometheus** (metrics), **Loki** (logs),
**PostgreSQL** (traces, LLM calls, eval results) and **Grafana** (UI). We do
not use the OpenTelemetry SDK/protocol.

Why that is a legitimate design choice (write this up in `docs/why-not-otel.md`):

| Problem with the OTel route | What we do instead |
|---|---|
| Many moving parts (SDK + Collector + 3 backends), heavy config | One ingest server, one URL |
| Prometheus pull model: every new app needs scrape config | Apps push events; Prometheus only ever scrapes the ingest server (1 target, forever) |
| Generic telemetry schema; LLM concepts bolted on | LLM-first schema: tokens, cost, prompt_version, eval score are core fields |
| Eval lives outside telemetry | Eval results use the same event pipeline and `trace_id` |

Costs we accept (say these out loud, do not hide them): no ready-made
auto-instrumentation libraries (we write thin ones for FastAPI, Celery, httpx,
SQLAlchemy, Redis), Python-first only, no vendor-neutral export. Always state
in the README that the stack is built on Prometheus, Loki, PostgreSQL and
Grafana. Building on open-source is normal; claiming otherwise would be
the thing that hurts you.

## 3. Goals / Non-goals

**Goals**
- G1. Instrument a Python app in <= 3 lines; no business-logic changes.
- G2. One dashboard for metrics + logs + traces + LLM + evals.
- G3. Same SDK local and prod; only `LLMOPS_URL` changes.
- G4. Eval results are time series next to latency/cost.
- G5. Fully local via Docker Compose; zero paid services.
- G6. Adding a new app needs **zero** infra config.

**Non-goals (v1):** custom storage engine, custom query language, custom
frontend framework (Grafana is the UI; one tiny HTML trace page is allowed),
non-Python SDKs, multi-tenant billing.

## 4. High-level architecture

```
 YOUR APP (local or prod)                       llmops-server (FastAPI)
 ┌────────────────────────────┐   HTTPS/JSON   ┌───────────────────────────────────┐
 │ FastAPI / Celery / scripts │   batched,     │ POST /v1/ingest   (events)        │
 │  llmops_toolkit SDK        │──gzip, async──►│ validate -> route by event type   │
 │   - middleware/signals     │   API key      │   metric-ish -> aggregate -> /metrics
 │   - LLM tracker            │                │   logs       -> Loki push API     │
 │   - log handler            │                │   spans/llm/eval -> PostgreSQL    │
 │   - online-eval sampler    │                │ GET /metrics (Prometheus scrapes) │
 └────────────────────────────┘                │ GET /ui/traces/{id} (waterfall)   │
                                               └───────┬───────────┬───────────┬───┘
                                                       ▼           ▼           ▼
                                                  Prometheus     Loki      PostgreSQL
                                                       └───────────┴───────────┘
                                                                   ▼
                                                                Grafana
                                                       (Prometheus + Loki + Postgres)
        Eval engine (CLI + online sampler) ── writes results through the same /v1/ingest
```

**Key rule:** the app only knows one URL (`LLMOPS_URL`). Everything behind it
can change without touching app code.

## 5. Components

### 5.1 SDK — `llmops_toolkit/`
Public API (keep tiny):

```python
import llmops_toolkit as lo

lo.init(service="job-hunter", env="local")  # reads env vars too
lo.instrument_fastapi(app)  # ASGI middleware
lo.instrument_celery(celery_app)  # signals + trace propagation


@lo.track_llm(provider="groq", model="llama-3.3-70b", prompt_version="v3")
def call_llm(messages): ...  # sync/async/streaming


with lo.span("retrieve_docs"):
    ...  # custom span
```

Internals:
- **Context:** `contextvars` hold `trace_id`, `span_id` (works with asyncio).
- **Propagation:** header `x-llmops-trace: <trace_id>-<span_id>` over HTTP and
  Celery task headers (W3C-style format, our own header name).
- **Event buffer:** bounded in-memory queue; background thread batches (every
  1s or 200 events), gzips, POSTs to the server. Queue full or server down ->
  drop oldest, never block, never raise (FR1).
- **Log handler:** stdlib `logging.Handler` converts records to `log` events
  with current `trace_id`.
- **Instrumentors (ours, thin):** FastAPI (ASGI middleware), Celery (signals),
  httpx (event hooks), SQLAlchemy (engine events), Redis (queue-depth poller).
  Each is optional; import only if the library is installed.

### 5.2 Event wire format (the contract)
The exact schema, field rules, limits, response codes and examples live in
**`docs/EVENT_CONTRACT.md`** (FROZEN). It is the single source of truth; do
not copy field lists into this file.

Summary: one endpoint (`POST /v1/ingest`), body is a JSON array of events, each
with a `type` of `span`, `llm`, `log`, `task`, `queue` or `eval`, plus
`service` and `env`. Timestamps are epoch seconds, durations are milliseconds.
Unknown fields are ignored. Prompt and response bodies are NOT sent unless
`LLMOPS_CAPTURE_CONTENT=true`.

### 5.3 Ingest server — `llmops_server/`
FastAPI app, the only thing the SDK talks to.
- `POST /v1/ingest`: auth via `Authorization: Bearer <key>`, validate with
  Pydantic, return 202 fast; heavy work done by a background writer.
- **Routing by type:**
  - `span`, `llm`, `task`, `eval` -> PostgreSQL (batched inserts)
  - `log` -> Loki push API (labels: service, env, level only; trace_id goes in the line)
  - all of the above also update **in-process Prometheus metrics** exposed at `GET /metrics`
- **Metrics exposed (names fixed, see Section 9):** `http_requests_total`,
  `http_request_duration_seconds`, `llm_requests_total`, `llm_tokens_total`,
  `llm_cost_usd_total`, `llm_latency_seconds`, `celery_task_duration_seconds`,
  `celery_task_total`, `celery_queue_depth`, `llmops_eval_score`,
  `llmops_eval_pass_rate`.
- `GET /ui/traces/{trace_id}`: single server-rendered HTML page (Jinja2) showing
  a span waterfall + attached logs + LLM calls. Grafana links to it.
- `GET /healthz`, `GET /v1/services` (for `llmops doctor`).
- Retention job: delete spans > 7d, LLM/eval rows > 90d (configurable).

### 5.4 LLM tracking (`instrumentation/llm.py`)
Wraps provider SDK calls (Groq, Gemini, OpenAI-compatible first). Captures
tokens (from response usage), cost (from `pricing.py` table), latency, time to
first token for streams, error type (`rate_limit`, `timeout`, `bad_json`,
`other`). Emits one `llm` event + one child `span`.

### 5.5 Backend monitoring
- FastAPI: rate, latency histogram, errors by route, in-flight requests.
- Celery: duration, state counts, retries, queue depth (Redis `LLEN`, polled
  every 10s), trace continues from the HTTP request that enqueued the task.
- DB/HTTP/Redis calls appear as child spans inside traces.

### 5.6 Logs
App `logging` -> SDK handler -> server -> Loki. Grafana "Logs" row filters by
service/level; every line carries `trace_id`, with a Grafana data link to
`/ui/traces/{trace_id}`.

### 5.7 Eval engine — `llmops_toolkit/eval/`
Two modes, one schema.

**Offline** — `llmops eval run evals/research_assistant.yaml --prompt-version v4`
```yaml
name: research_assistant
target: myapp.pipeline:answer          # callable(input) -> output
cases:
  - id: q1
    input: {question: "What is RAG?"}
    expect: {must_cite: true, contains: ["retrieval"], max_latency_s: 8}
evaluators: [citation_present, valid_json, keyword_match, faithfulness, relevance]
```
Evaluator types:
1. Deterministic: `valid_json`, `citation_present`, `keyword_match`, `deny_list`, `latency_budget`, `schema_match`
2. LLM-as-judge (1-5 rubric, judge model + rubric hash stored): `faithfulness`, `relevance`, `helpfulness`
3. Retrieval: `recall_at_k`, `context_precision`

**Online** — `LLMOPS_ONLINE_EVAL_SAMPLE=0.05` scores 5% of live LLM calls
off the request path; scores attach to the original `trace_id`.

**Outputs:** `eval` events (-> Postgres + `/metrics`), a markdown report with
delta vs previous run, and a non-zero exit code when any evaluator mean drops
more than a threshold (CI regression gate).

### 5.8 Storage schema (PostgreSQL; SQLite allowed in dev)
`spans(trace_id, span_id, parent_id, service, env, name, kind, start_ts, duration_ms, status, attrs jsonb)`
`llm_calls(id, trace_id, span_id, service, provider, model, prompt_version, input_tokens, output_tokens, cost_usd, latency_ms, ttft_ms, error, ts)`
`tasks(id, service, task, state, duration_ms, retries, trace_id, ts)`
`eval_runs(run_id, service, prompt_version, git_sha, mode, started_at)`
`eval_scores(run_id, case_id, evaluator, value, passed, reason, trace_id)`
Index on `(service, ts)`, `trace_id`. Migrations with Alembic.

### 5.9 Dashboards (Grafana, provisioned as code)
Dropdowns `service` and `env` drive every panel.

| Dashboard | Panels |
|---|---|
| Overview | req rate, error rate, p95 latency, LLM cost/hour, latest eval score |
| Backend | per-route latency, 5xx, Celery duration/failures/queue depth |
| LLM | tokens in/out, cost by model, latency by model, error types, cost/request |
| Logs & Traces | log stream, slow-trace table (Postgres), link to trace page |
| Evals | score trend per evaluator/prompt_version, pass rate, regressions, worst cases |

### 5.10 CLI (Typer)
`llmops up|down` (Compose stack) · `llmops init` (detect framework, print
snippet + env) · `llmops doctor` (server reachable, events arriving) ·
`llmops eval run|compare` · `llmops demo` (example app + traffic generator).

## 6. Connecting any app (local -> prod)

| Scenario | How |
|---|---|
| localhost | `llmops up`; SDK default `http://localhost:8765` |
| app in Docker Compose | same network; `LLMOPS_URL=http://llmops-server:8765` |
| prod on VPS/Render | run the same compose on a VPS; `LLMOPS_URL=https://obs.example.com`, `LLMOPS_API_KEY=...` behind TLS reverse proxy |
| Non-Python app | not supported in v1 (documented) |

Env vars: `LLMOPS_SERVICE`, `LLMOPS_ENV`, `LLMOPS_URL`, `LLMOPS_API_KEY`,
`LLMOPS_CAPTURE_CONTENT=false`, `LLMOPS_ONLINE_EVAL_SAMPLE=0.0`, `LLMOPS_DB_URL`.
Prod hardening: only the ingest server is public (TLS + key); Prometheus, Loki,
Postgres, Grafana stay private; retention configured.

## 7. Tech stack

| Concern | Choice | Why |
|---|---|---|
| SDK | pure Python, `contextvars`, `httpx`/`requests`, `threading`, `gzip` | few deps, easy to ship |
| Ingest server | FastAPI + Uvicorn + Pydantic v2 | you already know it |
| Metrics | `prometheus_client` in the server + Prometheus | standard, PromQL |
| Logs | Loki (HTTP push API) | cheap, Grafana-native |
| Traces/LLM/eval storage | PostgreSQL + SQLAlchemy + Alembic | familiar, queryable from Grafana |
| UI | Grafana provisioned + one Jinja2 trace page | no frontend framework needed |
| CLI | Typer | fast |
| Config | pydantic-settings | env-driven |
| Judge LLM | adapter, Groq default, Gemini optional | reuse existing keys |
| Tests | pytest, httpx TestClient, docker for integration | |
| CI | GitHub Actions: ruff, pytest, eval gate | shows eval-as-CI |
| Packaging | `pyproject.toml`, publish to PyPI at end | real product |

## 8. Repo structure

```
llmops-toolkit/
├── ARCHITECTURE.md  AGENTS.md  README.md  pyproject.toml
├── llmops_toolkit/                 # SDK (installed in user apps)
│   ├── __init__.py  config.py  context.py  buffer.py  transport.py  pricing.py  online.py
│   ├── instrumentation/ (fastapi.py celery.py llm.py logs.py httpx.py sqlalchemy.py redis_queue.py)
│   └── eval/ (dataset.py runner.py report.py client.py evaluators/{deterministic,judge,retrieval,registry}.py)
├── llmops_server/                  # ingest + API + trace page
│   ├── main.py  schemas.py  auth.py  routing.py  metrics.py  loki.py  db.py  retention.py
│   ├── models.py  migrations/  templates/trace.html
├── llmops_cli/main.py
├── docker/ (docker-compose.yml  prometheus/  loki/  grafana/{provisioning,dashboards})
├── examples/demo_app/  evals/example/  tests/  docs/ (quickstart.md prod-deploy.md why-not-otel.md)
```

## 9. Conventions (do not deviate)
- Metric prefixes: `http_`, `llm_`, `celery_`, `llmops_eval_`.
- Required metric labels: `service`, `env`. Eval adds `evaluator`, `prompt_version`.
- Never put trace_ids, user text or unbounded values in metric labels
  (cardinality). They belong in Postgres/Loki line content.
- Seconds for durations in metrics, ms in events, USD for cost, integer tokens.
- Event schema changes require a version bump (`/v2/`).

## 10. Functional requirements (testable)
- FR1. `lo.init()` never raises; server down -> app unaffected; startup cost < 50 ms.
- FR2. One FastAPI request yields a span, metrics, and logs sharing one `trace_id`.
- FR3. Celery task continues the enqueueing request's trace; queue depth updates <= 15 s.
- FR4. `@track_llm` records tokens/cost/latency/errors for sync, async, streaming.
- FR5. Eval run writes DB rows and shows in Grafana within 30 s.
- FR6. `llmops eval run` exits non-zero on regression beyond threshold.
- FR7. `llmops up` healthy in < 60 s; `llmops doctor` verifies it.
- FR8. Two different services selectable from the same dashboard dropdown.
- FR9. Ingest server handles >= 2,000 events/s on a laptop without dropping.

## 11. Non-functional requirements
- SDK overhead < 3% added request latency; bounded memory (queue cap).
- Privacy: no content capture by default; redaction hook available.
- Ingest never blocks the SDK: 202 fast, async writes.
- Python 3.10+; Linux/macOS/Windows (Docker Desktop).
- New user reaches a populated dashboard in <= 10 min (`docs/quickstart.md`).

## 12. Build phases (each ends with a runnable demo + acceptance check)

Detailed deliverables and the AUTOMATED acceptance check for each phase are in
`docs/PHASES.md`. The owner does not run anything locally: "Done when" below
means "green in GitHub Actions" (see `docs/CI_GATES.md`).

| # | Phase | Deliverable | Done when |
|---|---|---|---|
| 0 | Skeleton | installable package, config, CI | `pip install -e .`, `pytest` green |
| 1 | Stack in a box | compose: Prometheus, Loki, Postgres, Grafana, server stub | Grafana shows 3 healthy datasources |
| 2 | Contract + ingest | event schemas, `POST /v1/ingest`, auth, Postgres writer, `/metrics` | curl a sample event -> row in DB + metric visible |
| 3 | SDK core | `init`, context, buffer, transport (batch/gzip/drop-safe) | demo script sends events; killing server does not crash app |
| 4 | FastAPI + logs | ASGI middleware, log handler -> Loki, Overview + Backend dashboards | request shows metric + log + span with same trace_id |
| 5 | Celery + infra spans | signals, propagation, queue depth, httpx/SQLAlchemy/Redis spans | one trace spans HTTP -> Celery -> DB |
| 6 | LLM layer | `track_llm`, pricing table, LLM dashboard | cost/tokens/latency panels fill from demo app |
| 7 | Trace page | `/ui/traces/{id}` waterfall + Grafana data links | click slow request -> see waterfall + logs + LLM calls |
| 8 | Eval core | dataset loader, deterministic evaluators, runner, report | `llmops eval run` prints + stores scores |
| 9 | Judge + RAG evals + gate | LLM-as-judge, retrieval metrics, regression exit code | CI fails on a deliberately worse prompt |
| 10 | Eval -> dashboard | Evals dashboard with prompt_version trend | two prompt versions visible as a trend |
| 11 | CLI | `up/down/init/doctor/demo/eval` | fresh machine -> dashboard in 3 commands |
| 12 | Online eval | sampled live scoring tied to trace_id | live scores next to live latency |
| 13 | Prove generality | wire into job-hunter-pipeline + Multi-Agent Research Assistant | dropdown switches between both |
| 14 | Prod story | TLS + API key, prod-deploy doc, alert rules (error spike, cost spike, score drop) | one real app sending from a remote host |
| 15 | Polish | README + GIF, screenshots, PyPI, why-not-otel.md | public repo others run in 10 min |

**MVP cut:** phases 0-4, 6, 8, 10 (ingest, SDK, FastAPI, LLM, offline eval,
one trend panel). Add Celery (5), trace page (7), judge + gate (9) next; they
are the differentiators.

## 13. Risks and decisions
- **Biggest risk: scope.** Own SDK + own server is clearly more work than the
  OTel route. Do the MVP cut first; ship something runnable at every phase.
- **Server is a single point of failure/bottleneck.** Accepted for v1; SDK
  drops data rather than hurting the app; horizontal scale is a later phase.
- **Cardinality:** enforce Section 9 in review.
- **Judge bias/cost:** pin judge model and rubric version, store the hash with each score.
- **Competition (Langfuse, Phoenix):** our angle is backend + LLM + eval on
  one dashboard with zero-config adoption; demo the correlation story
  (cost spike <-> score drop <-> trace).
- **Interview question "why not OTel/Datadog?"** Answer from Section 2, with
  the trade-offs stated openly.

## 14. Success criteria
1. Fresh machine: `pip install` + `llmops up` + 2 lines in an app -> populated dashboard in <= 10 min.
2. Two real services on one dashboard via the dropdown, no infra changes to add the second.
3. Demonstrated story: prompt change -> eval drops -> CI fails -> dashboard shows regression with traces.
4. Same app works against local and remote server by changing only `LLMOPS_URL`.

## Appendix: Product UI (added 2026-10-18)
The product is an answer-first UI built by us (purpose-built React app served by `llmops-server` at `/`, reading a read API at `/api/v1`
backed by PostgreSQL rollups). Grafana remains available as an advanced view. Where this file says Grafana is the UI, the UI docs take
precedence: `docs/PRODUCT_UX.md`, `docs/UI_ARCHITECTURE.md`, `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/UI_PHASES.md`.
Existing backend behavior and contracts (`docs/EVENT_CONTRACT.md`, `docs/METRICS.md`) are unchanged.
