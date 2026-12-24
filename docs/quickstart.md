# Quickstart

Status: 0.2.0 (alpha): `pip install` + `llmops server` works without the checkout or Docker.

Built on PostgreSQL (traces, LLM calls, logs, evals) and the llmops server, which serves the UI.
Prometheus (metrics), Loki (logs) and Grafana (dashboards) are optional: `llmops up --advanced`.

## From pip, no Docker (`llmops server`)
```bash
pip install "llmops-toolkit[cli,server]"    # the server, the screens and the llmops command
llmops server    # http://127.0.0.1:8765/ ; writes a random LLMOPS_API_KEY to ./.env on first run
```
Your app itself needs only `pip install llmops-toolkit` (the SDK, three small dependencies). The package on PyPI
contains the screens; `pip install git+https://github.com/Aditya2OO4/llmops-toolkit` works too, because the built
screens are committed in `llmops_server/static` (CI fails if they are out of date).
Data goes to `LLMOPS_DB_URL`: by default a SQLite file in the current folder (`llmops-dev.db`), fine for
trying it out. For an app you keep running use PostgreSQL, for example with one line of Docker:
```bash
docker run -d --name llmops-postgres -e POSTGRES_USER=llmops -e POSTGRES_PASSWORD=change-me -e POSTGRES_DB=llmops -p 127.0.0.1:5432:5432 -v llmops-pg:/var/lib/postgresql/data postgres:16.4
LLMOPS_DB_URL=postgresql+psycopg://llmops:change-me@127.0.0.1:5432/llmops llmops server
```
`llmops server` listens on 127.0.0.1 only by default (`--port` to change). **Sign-in:** run `llmops password` to
set a password for the screens; after a restart everyone signs in (here too), `--host 0.0.0.0` is allowed, and a
signed-in person sees the full API key on Setup. `llmops password --print` shows the `.env` line for a server in
Docker; `--off` removes it. Without a password there is no sign-in, so
the screens, `/api/v1`, `/docs` and `/metrics` answer only callers on this machine (others get 403), and the
full API key is shown on Setup only there. `--host 0.0.0.0` is refused unless `LLMOPS_ALLOW_REMOTE_UI=true`
(the server then logs a warning): only do that with your own access control in front. Ingest (`/v1/*`),
`/healthz` and `/guard.js` always answer other machines. **Reverse proxy on the same machine:** the "this machine"
check looks at the address the connection comes from. A proxy (nginx, Caddy, a tunnel) running next to the server
connects from 127.0.0.1, so unless it sends `X-Forwarded-For` (and uvicorn runs with `--proxy-headers`) every
visitor looks local and can open the screens and see the API key. Forward only `/v1/ingest`, `/v1/services`,
`/healthz` and `/guard.js`, as `docker/caddy/Caddyfile` does, and answer 404 to everything else.
The Docker stacks set it (their port is published
on 127.0.0.1 only, or behind Caddy), so Setup there shows only the key hint: copy the key from `.env`. Without `[cli]` the `llmops` command prints the install line instead of a traceback.
`llmops up`, `llmops demo` and `llmops backfill` need the repository checkout (they say so otherwise).
The screens also guard against other websites: a page whose own name points at 127.0.0.1 cannot read the API
(a request whose `Host` is a dotted name that is not an IP address, `localhost`, your `LLMOPS_PUBLIC_URL` host or a
name in `LLMOPS_ALLOWED_HOSTS` gets 421), and a write that names another site as its `Origin` gets 403. If you open
the screens through your own DNS name, set `LLMOPS_ALLOWED_HOSTS=name1,name2` (or `LLMOPS_PUBLIC_URL`).

## The server image (Docker, no Python)
Each release is also an image for amd64 and arm64, with an SBOM and signed build provenance:
```bash
docker run -d --name llmops -p 127.0.0.1:8765:8765 -v llmops-data:/data \
  -e LLMOPS_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')" \
  -e LLMOPS_ALLOW_REMOTE_UI=true \
  ghcr.io/aditya2oo4/llmops-toolkit-server:latest
```
The screens are at http://127.0.0.1:8765/. Inside the container the server listens on all addresses, so it needs
either `LLMOPS_ALLOW_REMOTE_UI=true` with the port published on 127.0.0.1 only (as above), or a password:
`-e LLMOPS_UI_PASSWORD_HASH=...` with the value from `llmops password --print`. Data goes to a SQLite file in the
`/data` volume; set `LLMOPS_DB_URL` to a PostgreSQL URL for anything long-lived. The image runs as an unprivileged
user. Check where it was built with `gh attestation verify oci://ghcr.io/aditya2oo4/llmops-toolkit-server:latest
--owner Aditya2OO4`.

## From the checkout: three commands to populated screens (needs Docker)
```bash
python -m venv .venv && pip install -e ".[dev,cli,server,eval]"
llmops up        # first run writes .env with random passwords + API key; starts PostgreSQL + server
llmops demo      # demo app + traffic + example evals; prints where to look
llmops doctor    # server reachable, key accepted, events arriving
```
Your apps, in plain words: **http://127.0.0.1:8765/** (the llmops UI, served by the ingest server).

**Advanced (optional):** `llmops up --advanced` (or `llmops demo --advanced`) also starts Prometheus,
Loki and Grafana: http://127.0.0.1:3000 (user `admin`, password `LLMOPS_GRAFANA_ADMIN_PASSWORD` in
`.env`) with the LLMOps dashboards. Without them the server keeps every log in PostgreSQL and pauses
its Loki push quietly; `llmops doctor` reports them as `SKIP`. The **Advanced** screen
(`/advanced`) shows which parts run, links to Grafana when it is reachable, to `/metrics` and to the
API docs, and lists the keyboard shortcuts (`g` then `o` / `a` / `r` / `i` / `q`).
Plain compose works too: `docker compose -f docker/docker-compose.yml [--profile advanced] [--profile demo] up -d`.
Ingest server: http://127.0.0.1:8765. `llmops down` stops it (`-v` deletes data). If a host port is
taken, set `LLMOPS_POSTGRES_PORT`, `LLMOPS_GRAFANA_PORT`, `LLMOPS_SERVER_PORT`,
`LLMOPS_PROMETHEUS_PORT` or `LLMOPS_LOKI_PORT` in `.env` (see `.env.example` for all settings).

## Add it to your app
The easiest way: open **http://127.0.0.1:8765/setup**. On a fresh install `/` takes you there. It shows the
install command and the lines to paste (FastAPI, Celery or plain Python) with this server's address and API key
already filled in, then waits for your app's first event (it checks every 2 s) and says "Connected". If nothing
arrives within a minute it lists what to check (server reachable, right key, `llmops doctor`).

Or from a terminal:
```bash
llmops init path/to/your/project
```
It scans the project (dependency files and `.py` sources, skipping virtualenvs) for FastAPI, Celery
and OpenAI / Groq / Anthropic / Gemini SDKs, finds `app = FastAPI()` / `Celery()` lines, and
prints the lines to add plus the env vars (with the API key from `.env`). It writes nothing:

```python
import llmops_toolkit as lo

lo.init(service="my-app")  # never raises; reads LLMOPS_* env vars
lo.instrument_fastapi(app)
```
Then run the app, send a request, and `llmops doctor --service my-app`.

Complete small apps for **OpenAI**, **Anthropic** and **LangChain** are in [examples/](../examples/README.md):
one file each, with the commands to run them at the top.

## CLI reference
| command | does | exit codes |
|---|---|---|
| `llmops server [--host] [--port]` | run the server + UI in this terminal, no Docker (127.0.0.1:8765; key in `.env`, data in `LLMOPS_DB_URL`) | 0 stopped, 1 server extra missing or no key |
| `llmops up [--demo] [--advanced]` | (checkout) start PostgreSQL + server (`--demo` adds Redis, Celery worker, fake LLM; `--advanced` adds Prometheus, Loki, Grafana); creates `.env` if missing | compose's |
| `llmops down [-v]` | stop it (`-v` also deletes data) | compose's |
| `llmops backfill` | rebuild the last 7 days of the UI's summary tables from stored data (older days are kept; safe to repeat; the first start fills empty tables by itself) | 0, 1 |
| `llmops init [PATH] [--service]` | detect frameworks, print snippet + env | 0, 1 bad path |
| `llmops doctor [--service] [--max-age]` | config, server, API key, events per service/env (via `GET /v1/services`), Prometheus/Grafana for a local server (`SKIP` when not started) | 0 ok (warnings allowed), 1 a check failed |
| `llmops demo [--rounds] [--no-up] [--no-evals] [--advanced]` | demo app + traffic + v1/bad-v1 evals | 0, 1 something unexpected |
| `llmops eval run` / `compare` | see below | 0, 1, 2, 3 |
| `llmops map scan DIR [--include-tests] [--max-files] [--max-file-kb] [--time-budget]` | print the code map JSON of a folder: routes, Celery tasks, AI calls, databases, outside calls (read with `ast`, never run; no server needed) | 0, 2 not a folder |
| `llmops version` | installed version | 0 |

`llmops up/down/demo/backfill` use `docker/docker-compose.yml` of the checkout (or `LLMOPS_COMPOSE_FILE`).
`GET /v1/services` (API key required) lists service/env pairs seen since the server started.

## Send an event (Phase 2)
```bash
curl -X POST http://127.0.0.1:8765/v1/ingest   -H "Authorization: Bearer $LLMOPS_API_KEY" -H "Content-Type: application/json"   -d '[{"type":"queue","service":"my-app","env":"local","ts":1760000000,"queue":"default","depth":3}]'
# -> {"accepted":1,"rejected":0,"errors":[]}; then see celery_queue_depth at :8765/metrics
```
Contract: `docs/EVENT_CONTRACT.md`. Metrics: `docs/METRICS.md`.

## Use the SDK (Phase 3)
```python
import llmops_toolkit as lo

lo.init(service="my-app", env="local")  # LLMOPS_URL / LLMOPS_API_KEY from env
with lo.span("retrieve_docs", attrs={"k": 5}):
    ...  # nested spans share one trace_id
```
Events are buffered (cap `LLMOPS_QUEUE_MAX`, default 10000, and about `LLMOPS_QUEUE_MAX_BYTES`, default 32 MiB, 0 = count only; oldest dropped), batched every 1 s
or 200 events, gzipped, retried on 429/5xx, and flushed at interpreter exit. A dead server never
raises into or blocks your app. Set `LLMOPS_URL=` (empty) to disable sending.
`LLMOPS_URL` defaults to `http://127.0.0.1:8765`. If `LLMOPS_API_KEY` is empty, `init()` logs one warning
(the server refuses every event without it) and `llmops doctor` says "LLMOPS_API_KEY not set".
On Windows, `$env:LLMOPS_API_KEY = "..."` applies to the current PowerShell window only.
Try it: `LLMOPS_API_KEY=... python examples/demo_app/sdk_demo.py`.
The server queues what it accepted before storing it: about `LLMOPS_WRITER_QUEUE_MAX_BYTES` (default
128 MiB, and `LLMOPS_WRITER_QUEUE_MAX` rows, default 50000) for the database and `LLMOPS_LOKI_QUEUE_MAX_BYTES`
(default 64 MiB) for Loki; 0 = count only. At 90% of the database queue it answers 429 and the SDK holds
its events and sends them again.

## Instrument a FastAPI app (Phase 4)
```python
import logging
import llmops_toolkit as lo
from fastapi import FastAPI

logging.basicConfig(level=logging.INFO)  # INFO records only reach the SDK if the root level allows
lo.init(service="my-app", env="local")
app = FastAPI()
lo.instrument_fastapi(app)  # one span per request, route TEMPLATE as the label
```
- Each response carries `x-llmops-trace: <trace_id>-<span_id>`; an incoming header continues that trace. If your app is open to the public, anyone can send that header and attach their requests to one trace. Set `LLMOPS_ACCEPT_TRACE_HEADER=false` to ignore incoming headers (calls between your own services then start new traces), and `LLMOPS_ECHO_TRACE_HEADER=false` to stop sending the header back.
- `/healthz`, `/health` and `/metrics` are not traced (pass `exclude_paths=` to change).
- Log records become `log` events with the request's `trace_id` (set `LLMOPS_CAPTURE_LOGS=false`
  to disable, `LLMOPS_LOG_LEVEL` for the minimum level; the SDK's own logs are never forwarded).
  **Logs are captured by default** (message, traceback and `extra` fields of every INFO+ record of your app) and
  stored for 7 days, so anything your app logs, such as a key or an email address, is stored too. To keep secrets out:
  `LLMOPS_LOG_IGNORE_LOGGERS=audit,payments.raw` skips those loggers (and their children);
  `LLMOPS_REDACT_PATTERNS='["sk-[A-Za-z0-9]+", "[^ ]+@[^ ]+"]'` (a JSON list of regular expressions) replaces matches with
  `[redacted]` in log messages and in span and log attribute values. URL parts of outgoing calls that look like a token
  (20+ letters and digits, such as a Telegram bot path) are always masked. With `LLMOPS_CAPTURE_CONTENT=true`, captured prompt, reply and SQL text (and the text sent to the online-eval judge) is also masked for emails, bearer tokens, JWTs, common API key shapes and card numbers (`LLMOPS_REDACT_BUILTIN=false` turns this off; your patterns above still apply).
- Grafana (http://127.0.0.1:3000) has **LLMOps / Overview** and **LLMOps / Backend** with `service`
  and `env` dropdowns. Run the demo: `uvicorn examples.demo_app.app:app` with `LLMOPS_API_KEY` set.
- Dashboards are generated: edit `scripts/gen_dashboards.py`, run it, commit the JSON.

## Celery, Redis, httpx and SQLAlchemy (Phase 5)
```python
celery_app = Celery("my-app", broker="redis://localhost:6379/0")
lo.init(service="my-app")  # call in BOTH the API and the worker process
lo.instrument_celery(celery_app)  # publish span, header propagation, task span + events
```
- The trace continues from the HTTP request into the worker through the `x-llmops-trace` task header.
  Spans inside the task (SQLAlchemy statements, httpx calls) nest under the task span.
- With a Redis broker, queue depth (`LLEN`) is polled every `LLMOPS_QUEUE_POLL_INTERVAL` seconds
  (default 8) and shown as `celery_queue_depth`. Priority-suffixed queues are not counted.
- httpx and SQLAlchemy are patched automatically when installed (`LLMOPS_AUTO_INSTRUMENT=false` to
  turn off). They only record inside an active trace. SQL text is only recorded with
  `LLMOPS_CAPTURE_CONTENT=true`; URLs are recorded without query strings.
- Prefork workers are supported: the SDK restarts its sender thread after `fork()`. A child process that ends with `os._exit()` (for example `multiprocessing` workers) skips the flush at exit and can lose up to a second of buffered events.
- At exit the SDK waits up to 5 seconds (7 with online eval) to send what is buffered; a dead server makes a script's exit that much slower.
- **Where a step lives in your code (for the App map).** Each request, background job, `@track_llm` function and
  `lo.span(...)` block also records three small attributes: `code.function` (e.g. `myapp.pipeline.answer`), `code.file`
  (the path **relative to the folder your app started in**, forward slashes, e.g. `myapp/pipeline.py`) and `code.line`
  (where the function starts, or the line of the `with lo.span(...)`). Absolute paths are never sent, code from installed
  packages and the standard library is not described, and no source code, arguments or return values are read. They go
  only to your own llmops server. `LLMOPS_CODE_LOCATION=off` sends none of them. Give a step a plain name with
  `lo.span("retrieve", attrs={"step.label": "Find matching documents"})` (up to 80 characters).
- Install extras: `pip install "llmops-toolkit[celery]"`.
- Demo: `llmops up --demo` adds Redis and a demo worker; then run the demo API (see above) and open
  `/enqueue/5`. Set `LLMOPS_REDIS_PORT` if 6379 is taken.

## Track LLM calls (Phase 6)
```python
@lo.track_llm(provider="groq", model="openai/gpt-oss-120b", prompt_version="v3")
def answer(messages):
    return client.chat.completions.create(model="openai/gpt-oss-120b", messages=messages)
```
- Works on sync and async functions, and on streams (a returned stream or a generator):
  the call is recorded when the stream ends, is closed, or fails. TTFT = time to the first content chunk.
- Tokens come from the response's usage (OpenAI-compatible, Anthropic and Gemini shapes). For OpenAI
  streams pass `stream_options={"include_usage": True}`, otherwise tokens/cost are 0 (one warning).
- Cost = tokens x `llmops_toolkit/data/prices.json` (USD per 1M tokens, a snapshot - verify it).
  Override or add models with `LLMOPS_PRICING_FILE=/path/prices.json` (same format).
- Errors are classified as `rate_limit` (HTTP 429), `timeout`, `bad_json` or `other`, recorded, and
  re-raised unchanged.
- Each call emits one `llm` event + one `llm` span (child of the current span; HTTP calls made inside
  nest under it). Prompt/response text is only sent with `LLMOPS_CAPTURE_CONTENT=true`.
- Grafana **LLMOps / LLM**: tokens, cost by model, cost/request, latency, errors by type, TTFT,
  per-prompt-version table and recent calls (with trace_id).
- Demo: `llmops up --demo` starts a fake OpenAI-compatible LLM on :8089; run the demo API and open
  `/llm?prompt=hi`, `/llm?prompt=hi&stream=true`, or prefix the prompt with `[429]`, `[timeout]`, `[badjson]`.

## Trace page (Phase 7)
Open `http://127.0.0.1:8765/ui/traces/<trace_id>` (every instrumented response carries the id in
`x-llmops-trace`). The page shows:
- a span waterfall (tree order, bars on a shared timeline, attributes under each span),
- the trace's LLM calls (model, prompt version, tokens, cost, latency, TTFT, error),
- the trace's logs, fetched from Loki by trace_id (if Loki is down the page says so and still renders).

From Grafana: in **LLMOps / Logs & Traces** and **LLMOps / LLM** click a `trace_id` cell; in any logs
panel expand a line and click **Open trace**. If the browser reaches the server on another URL (e.g.
prod), set `LLMOPS_TRACE_UI_URL` for Grafana and regenerate dashboards with the same variable
(`python scripts/gen_dashboards.py`).

## Offline evals (Phase 8)
```bash
pip install "llmops-toolkit[eval]"
llmops eval run evals/example/research_assistant.yaml --prompt-version v1
```
A dataset is YAML: `name`, `target` (`module:function`, called with each case's `input`; sync or
async), optional `service` and `prompt_version`, a list of `evaluators` and `cases`
(`id`, `input`, `expect`). See `evals/example/research_assistant.yaml`.

| evaluator | reads | passes when |
|---|---|---|
| `valid_json` | output | output is a dict/list or parses as JSON |
| `citation_present` | `must_cite` (default true) | text has `[1]`, `(Author, 2020)` or a URL |
| `keyword_match` | `contains`, `min_fraction` (default 1.0) | enough keywords appear (value = fraction found) |
| `deny_list` | `words` (dataset) + `deny` (case) | none of them appear |
| `latency_budget` | `max_latency_s` | case latency within budget (value = budget/latency if over) |
| `schema_match` | `schema` (JSON-Schema subset) | output matches the schema |

Settings come from the case's `expect` first, then from the evaluator's params in `evaluators`.
An evaluator that has nothing to check for a case is skipped for that case.

- The target sees the prompt version in `LLMOPS_PROMPT_VERSION`.
- Each case runs inside a span, so every score's `trace_id` opens the case's trace page (with the
  pipeline's LLM calls).
- Output: a markdown report (means, pass rates, worst failures) on stdout, results in
  `.llmops/evals/<dataset>/<run_id>.json|.md`, and `eval` events to the server (Postgres +
  `llmops_eval_score` / `llmops_eval_pass_rate`). `--no-send` keeps it local.
- Exit codes: 0 ok, 1 bad dataset/target/baseline, 2 scores could not be delivered to the server,
  3 regression versus `--baseline` (see below).

### LLM-as-judge and retrieval evaluators (Phase 9)
| evaluator | reads | passes when |
|---|---|---|
| `faithfulness` | output `contexts` (or case `expect.context`), `min_score` (default 4) | judge scores 1-5 that every claim is supported by the context |
| `relevance` | case input `question`, `min_score` (default 4) | judge scores 1-5 that the answer addresses the question |
| `recall_at_k` | output `retrieved` ids, `expect.relevant`, `k` (default 5), `min_recall` (default 1.0) | share of relevant ids in the top k |
| `context_precision` | same, `min_precision` (default 0.5) | rank-aware precision of the top k (relevant docs ranked first score higher) |

Judge scores are stored normalised (`value = (score - 1) / 4`) with the 1-5 score in `raw`. The judge
is any OpenAI-compatible endpoint:

```bash
export GROQ_API_KEY=...                    # default judge: Groq, openai/gpt-oss-20b
# or: LLMOPS_JUDGE_PROVIDER=openai LLMOPS_JUDGE_BASE_URL=https://api.openai.com/v1 #     LLMOPS_JUDGE_MODEL=gpt-4o-mini LLMOPS_JUDGE_API_KEY=...
```
Every judge score records the judge provider/model, rubric version and rubric prompt hash: in the
results JSON (`scores.<evaluator>.meta`), in the report's "Judge:" line, and on a `judge <evaluator>`
span in the case's trace (`spans.attrs`). Judge calls are tracked LLM calls (cost shows in the LLM
dashboard with `prompt_version` `judge-<rubric>-v<version>`). If the judge is unreachable the score is
0, so the gate fails loudly rather than passing silently.

### Regression gate
```bash
llmops eval run evals/example/research_assistant.yaml -p v1                      # baseline
llmops eval run evals/example/research_assistant.yaml -p bad-v1 --baseline latest  # exit 3
llmops eval compare .llmops/evals/research_assistant/<base>.json .llmops/evals/research_assistant/<new>.json
```
`--baseline` takes a results JSON path, a run_id in `.llmops/evals/<dataset>/`, or `latest` (the most
recent earlier run). The gate fails (exit 3) when any evaluator's mean drops by more than
`--threshold` (default 0.05, env `LLMOPS_EVAL_THRESHOLD`). Evaluators present on only one side are
shown but never fail it. In CI, commit a baseline results JSON and pass its path. The failing run's
scores are still saved and sent, so the dashboard shows the drop.

## Evals dashboard (Phase 10)
Grafana **LLMOps / Evals** (same `service` / `env` dropdowns, plus a **Regression threshold** box,
default 0.05):

| panel | source | shows |
|---|---|---|
| Latest offline score / Pass rate | Prometheus | mean over evaluators of the latest run per prompt_version |
| Eval runs / Regressions | Postgres | runs in the time range; evaluator drops beyond the threshold |
| Score / pass rate per evaluator and prompt_version | Prometheus `llmops_eval_score`, `llmops_eval_pass_rate` | one line per `evaluator @ prompt_version (mode)` |
| Score trend per run (offline) | Postgres | one point per run - the full history (Prometheus keeps only the latest run per version) |
| Regressions vs previous run | Postgres | per evaluator, each run's mean vs the previous offline run of the service/env |
| Worst cases (failed scores) | Postgres | lowest failed scores with reason; click `trace_id` for the case's trace |
| Runs | Postgres | run_id, prompt_version, git sha, cases, mean score, pass rate |

Try it: run the example dataset with `-p v1`, then `-p bad-v1`, and open the dashboard. The
regressions table compares consecutive runs per evaluator within one service/env, so give each
dataset its own `service` if you evaluate several.

## Online eval: score live LLM calls (Phase 12)
```bash
LLMOPS_ONLINE_EVAL_SAMPLE=0.05            # score 5% of calls (default 0 = off)
LLMOPS_ONLINE_EVAL_EVALUATORS=relevance   # comma-separated evaluator names (default relevance)
GROQ_API_KEY=...                          # the judge (see LLMOPS_JUDGE_* above)
```
Every `@lo.track_llm` call is sampled when it starts. A sampled call that succeeds (streams too,
scored on the full text) goes to a bounded queue (`LLMOPS_ONLINE_EVAL_QUEUE_MAX`, default 100;
extra samples are dropped) and one background thread scores it, so **the request never waits for
the judge**. Scores are `eval` events with `mode=online`, the request's `trace_id` and
`case_id` = the LLM call's span id; the judge's span and call appear in the same trace. Dashboards:
LLMOps / Evals lines with `(online)` (15-minute rolling mean), and the Runs table
(`online-<service>-<prompt_version>-<day>`).

- Evaluators get the last user message as the question and the reply text as the answer.
  Evaluators that need expectations (`keyword_match`, `recall_at_k`, ...) skip online calls.
- The prompt and reply are sent to the judge endpoint (even with `LLMOPS_CAPTURE_CONTENT=false`);
  only scores and the judge's one-line reason are stored.
- An evaluator that fails is skipped (one warning), not scored 0: there is no gate online.
- Pending samples get up to 2 s at process exit; calls made by the judge are never sampled.
- With `instrument_fastapi`, the scorer waits until no request is in flight (max 0.5 s) before
  scoring, so the judge's CPU work does not slow requests. CI measures the added request latency
  with sample=1.0 against sample=0 (interleaved requests): about 0 ms.
- `llmops demo` runs the demo app with `LLMOPS_ONLINE_EVAL_SAMPLE=1.0` and the fake judge.

## Several services on one stack (Phase 13)
Nothing in the stack is per-service: point any number of apps at the same `LLMOPS_URL` with
different `LLMOPS_SERVICE` names and they show up as separate entries in every dashboard's
**Service** dropdown and in `llmops doctor`. Two independent examples prove it in CI:

| example | kind | instrumented with |
|---|---|---|
| `examples/jobboard/app.py` | FastAPI + SQLite (SQLAlchemy) + LLM `/match` | `init()`, `instrument_fastapi`, `track_llm` |
| `examples/research_agent/agent.py` | plain asyncio script, no web framework, calls jobboard | `init()`, `span`, `track_llm` on an async stream |

Both read their service name only from `LLMOPS_SERVICE`.

### One trace across services
By default the SDK never adds its trace header to outgoing httpx requests, so trace ids don't
leak to LLM providers or other third parties. List your own services to opt in:
```bash
LLMOPS_PROPAGATE_HOSTS=jobboard,api.internal:8080   # host or host:port, comma-separated
```
Calls to those hosts carry `x-llmops-trace`, and the called service (with `instrument_fastapi`)
continues the trace. The trace page then shows both services' spans in one waterfall.

## Production (Phase 14)
See [prod-deploy.md](prod-deploy.md): `docker/docker-compose.prod.yml` with Caddy (automatic
HTTPS, only the SDK endpoints public), Grafana and the trace page on loopback (SSH tunnel),
no host ports for Postgres/Prometheus/Loki, alert rules (`docker/prometheus/alerts.yml`, also
loaded by the dev stack) and data retention (`python -m llmops_server.retention --once`).

**Run one server process per database.** Do not start the llmops server with `--workers 4` or as several
replicas: each process has its own `/metrics` (Prometheus would see a different one on each scrape), its own
writer queue and its own beacon rate limits (so the limits multiply). PostgreSQL advisory locks make a second
process mostly harmless (migrations run one at a time, and retention, the Needs attention evaluation and alerts
run in one process per round, so an alert is not sent twice; CI starts two real processes on one database to
check this), but they do not fix the three points above. One
process handles thousands of events per second; scale your apps, not the llmops server.


## Product UI (phase U0)
The server serves the UI at `/` and its read API at `/api/v1` (`docs/UI_API.md`); every older route
(`/v1/*`, `/metrics`, `/healthz`, `/ui/traces/*`, `/docs`) behaves as before. The UI reads small
per-minute summary tables in Postgres, filled at ingest and by `llmops backfill`.

Try the UI with demo data, no server or Docker needed (Node 22.12+):
```bash
cd ui && npm ci && npm run dev:mock     # http://127.0.0.1:5173/?scenario=degraded
```
Scenarios: healthy, degraded, cost-spike, quality-regression, silent, empty, error (a "Demo data" menu
switches them).

Overview (`/apps/<app>`) answers "Is my app OK right now?": a one-sentence verdict, the Pulse (one tick
per minute for the last hour: height = requests, amber = slow, red with a dot = failing, gap = no
requests), four numbers with their comparison (reliability, speed, AI spend, answer quality), what
needs attention (with a link to the evidence) and recent prompt-version changes. The time range
switch (last hour / 24 hours / 7 days) is kept in the URL. Against a running stack: `npm run dev` (proxies `/api` to http://127.0.0.1:8765).
Checks: `npm run typecheck && npm run lint && npm run lint:copy && npm test -- --run && npm run build && npm run e2e`.

### Needs attention (phase U3)
`/apps/<app>/attention` answers "What should I fix first?". The server checks every app and
environment every 60 seconds with simple, fixed rules (no AI involved; `docs/INSIGHTS.md`): failing
or slow routes, new error messages, AI rate limits and timeouts, spend spikes, longer prompts, quality
drops between prompt versions, failing background jobs, and apps that went quiet. Each finding says
why it matters, what to check, links to the evidence, and shows "How we decided" (the rule and its
numbers). "Snooze for 24 hours" hides one (it comes back sooner if it gets worse); a problem that
stops for 10 minutes moves to the Resolved tab by itself. Overview shows the top three.

Tune the thresholds by copying `llmops_server/insights/insights.yaml`, changing what you need and
pointing the server at it:
```bash
LLMOPS_INSIGHTS_CONFIG=/path/to/insights.yaml   # keys you leave out keep the defaults
LLMOPS_INSIGHTS_INTERVAL_S=60                   # how often the rules run; 0 turns them off
LLMOPS_INSIGHTS_RESOLVE_AFTER_S=0               # 0 = resolve after 10 quiet minutes (insights.yaml)
```
Findings live in the `insights` table; resolved ones are deleted after `LLMOPS_RETENTION_ROLLUPS_DAYS` (90).

### Requests and request story (phase U4)
`/apps/<app>/requests` answers "Which requests failed or were slow?" with Failed, Slowest and Recent tabs
(time, request, how long, result, AI cost); links from Needs attention open it already filtered to the
route. Each row opens `/requests/<id>`, the request story: how long it took and how much of that was
the AI model, every step in plain words with a bar for its share of the time, the request's log lines at
the moment they were written, tokens and cost, and "Details" with the raw spans. Stories are kept for
7 days (`LLMOPS_RETENTION_SPANS_DAYS`). The older page at `/ui/traces/<id>` still works.

### AI usage (phase U5)
`/apps/<app>/ai` answers "Where do my time and money go?": what you spent on AI in the chosen range
and how that compares with usual, spend over time (shaded: the usual range at this time of day; a
dashed line where a new prompt version started), ranked bars by model and by prompt version (calls,
typical speed, failures) and the five most expensive requests, each opening its story. Numbers come
from what `lo.track_llm` records; prices are in `llmops_toolkit/data/prices.json`.

### Quality (phase U6)
`/apps/<app>/quality` answers "Did my last change make answers better or worse?". Run an offline
eval for each prompt version (`llmops eval run <dataset> -p v2`), then the screen compares the
newest version with the one before (pick any two with Before / After): each check before and after
on 0-100, Better / Same / Worse (same = within 2 points) and by how much, and the cases that got
worse. A case shows its question and answer only if the app ran with `LLMOPS_CAPTURE_CONTENT=true`.
Versions that only have live (sampled) scores are labelled "Live sample", test runs "Test run".
When a version scores clearly lower on a check, Needs attention shows a finding (QUAL-001) that
links to this comparison; the Overview "Answer quality" number links here too.

## See how your app works (App map)
`/apps/<app>/map` (press `g` then `m`) answers "How does my app work, and where do time and money go?". It draws the steps your
app actually took in the chosen range and what started what: each endpoint, background job, AI call, database lookup and call to
another app or website, with how often it ran, how many failed, a typical time and what it cost. It shows **what ran**, not all
of your code, and it is built from the requests your app already sends: nothing extra to install.

- **Answer first:** "job-hunter has 14 steps. Most of the time goes to `score_resume`, which asks the AI model." A failing step is named in
  words ("POST /apply is failing: 12 of every 100 calls failed").
- **Picture or list:** from 768 px wide the steps are drawn in columns (what starts work on the left) with arrows; every box is a
  button and the arrow keys follow the arrows. On a phone, with more than 40 steps, or at 200% zoom you get the ranked list.
  **Show** changes what bars and emphasis mean (time, cost or failures); **View** switches picture and list.
- **Open a step** to see where it lives in your code ("as last seen"), what calls it and what it calls, how it compares with before,
  its last failure, and links to **See failed requests** and **Open that request**. On a request story each step has **See this step on the
  app map**.
- **Where a step lives** comes from three small attributes the SDK adds (`code.function`, `code.file`, `code.line`), a path relative to
  the folder your app started in; see [Use the SDK](#use-the-sdk-phase-3). `LLMOPS_CODE_LOCATION=off` turns it off; give a step a plain name with
  `lo.span("retrieve", attrs={"step.label": "Find matching documents"})`.
- **Still learning / endpoints only / old toolkit:** with fewer than 20 requests the map says it is still learning and makes no claims;
  with only endpoints it shows how to see inside a request (`with lo.span("find_documents"): ...`); an app on an older toolkit shows its steps
  without file and line and says how to update.
- Counting happens when events arrive (no scan of raw spans): `steps`, 10-minute `step_rollups` and `step_edges`, kept 15 days
  (`LLMOPS_RETENTION_MAP_DAYS`). After an upgrade the map is built from the spans already stored on the first start, and
  `llmops backfill` rebuilds it. Apps that send under several app names get one map per name; an arrow between names is not drawn.

### All code: parts that never ran (optional)
The switch at the top of the map, **What ran | All code**, shows every part of your code the server can find by reading it: each
endpoint, background job, AI call, database and outside call, with what ran laid on top. Parts that exist but did not run in the
range are marked **Never seen running**. It is off until you tell the server where your code is:

```bash
LLMOPS_CODE_MAP_ROOT=/path/to/your/app llmops server
# Docker: mount the code read-only and point at it
docker run -v /path/to/your/app:/code:ro -e LLMOPS_CODE_MAP_ROOT=/code ... ghcr.io/aditya2oo4/llmops-toolkit-server
```

- Your code is **read, never run, changed or uploaded**: only `.py` files, parsed with Python's `ast`. The screen gets names, file
  and line numbers and the first line of each docstring (keys masked), never function bodies; nothing is stored.
- It is a best effort: it shows what can be followed for certain, and says how many calls could not be followed (for example a
  function picked while the app runs). **Show** filters by kind, **Find** searches names, paths and files; open a part for its file
  and line, what it does, what it calls and uses, and its numbers.
- **Not measured** means the toolkit cannot see it: an AI call outside `@lo.track_llm`, or a function, database or outside call
  (the running app does not say which line made those). Things that ran but match no part of the code are listed under
  **Ran, but not found in the code**.
- No server? `llmops map scan ./myapp > map.json` prints the same JSON. Details and the JSON schema: [docs/APP_MAP.md](APP_MAP.md#part-2-all-code-the-code-map).

## Guard: notice unusual visitors (G0)
Nothing to set up. The SDK adds an anonymous visitor id (`client.id`, a salted hash of the IP prefix and user-agent; the raw IP
never leaves your app; for click timing the llmops server sees it once, hashes it and writes no access log line) to request spans, and Needs attention can then say "One visitor is sending many more requests than usual"
or "A visitor reached /admin". Guard only notifies; it never blocks, slows or changes a response.
- Choose **Ignore this client** on a finding for your own monitors or team. **Mark as expected** is for a private page that is meant to be open.
- Set `LLMOPS_GUARD_SALT` (any secret string) to keep ids stable across restarts. With more than one web worker (`uvicorn --workers`, gunicorn) every worker needs the **same** salt, or one visitor gets a different id in each worker and counts are split; the SDK warns once when it is missing. `LLMOPS_GUARD_CLIENT_ID=false` turns the id off. The id is pseudonymous, not anonymous: anyone who knows your salt can test guesses against it, so keep it secret.
- Thresholds and the private-route list are in `llmops_server/guard/guard.yaml` (copy it and point `LLMOPS_GUARD_CONFIG` at it).
- GUARD-004/005 (prompt injection, secrets in answers) are off by default and need `LLMOPS_CAPTURE_CONTENT=true`.
- Behind a proxy, run uvicorn with `--proxy-headers` so the visitor is the real client, not the proxy.

### Get told about unusual visitors (G3, optional)
Open Needs attention, then **Set up alerts** (or press `g` then `n`). Alerts are off until you turn them on, and only things that start after that are sent.
- **Webhook:** paste an address; we send a small signed JSON message (`docs/UI_API.md`, "Guard: alerts"). Slack, Teams and automation tools can receive it.
- **Email:** set these on the server, then add addresses on the screen: `LLMOPS_SMTP_HOST`, `LLMOPS_SMTP_PORT` (587), `LLMOPS_SMTP_USER`, `LLMOPS_SMTP_PASSWORD`, `LLMOPS_SMTP_FROM`. Passwords never go through the screen.
- Things worth a look or needing action go out about a minute after we notice; low-priority notes are collected into one daily summary. Quiet hours hold messages until they end.
- `LLMOPS_PUBLIC_URL` puts a link to this app's Needs attention page in each message. Webhooks to private or local addresses are refused unless `LLMOPS_NOTIFY_ALLOW_PRIVATE=true`.
- Alerts only tell you. Nothing is ever blocked. Use **Send a test message** to check the setup.

### Watch how visitors click (G1, optional)
On Setup, step 4 gives one line to paste into your pages: `<script src="http://SERVER/guard.js" data-service="my-app" data-env="production" data-key="..." defer></script>`.
`data-key` is the public beacon key `LLMOPS_BEACON_KEY`: its own random value (written to `.env` by `llmops up` / `llmops server`),
never derived from the API key, at least 16 characters and different from it; without it the beacon is off and step 4 is hidden.
Change it whenever you like without touching your apps' API key.
Beacon reports are unauthenticated by nature (the key is in your page), so the server limits them before they reach the
database: `LLMOPS_BEACON_MAX_PER_PREFIX` (default 60 events per IP prefix per minute; the User-Agent does not count),
`LLMOPS_BEACON_MAX_PER_MINUTE` (3000 for all pages together) and `LLMOPS_BEACON_MAX_PER_DAY` (200,000 stored per app per day).
Report times are clamped to the server clock +/- 5 minutes. Set `LLMOPS_BEACON_ALLOWED_ORIGINS=https://shop.example,...` to accept
reports only from your own pages (checked against the browser's `Origin` header).
Reports are taken only for apps that already sent events with the API key, `page` must be a plain path (`/cart/:id`, no
address or spaces), and reports never add entries to `llmops doctor`. The timing numbers themselves cannot be checked, so a
browser finding is a hint, never proof.
It sends only timing numbers (time between clicks, counts, pages per minute, form fill time), nothing anyone types or sees, and nothing at all when Do Not Track or Global Privacy Control is on.
It keeps the times of the last page visits (numbers) in the tab's `sessionStorage` (key `_lg`, gone when the tab closes); mention that in your consent text if your law counts that as storage. Page addresses with numbers, hex ids, emails or segments over 24 characters are sent as `:id`; other names are sent as they are, so for private names add `data-pages="users,cart"` (only those first segments are named, every later segment becomes `:id`, other first segments become `:other`) or `data-page="/users/:name"` (a fixed name for that page) to the script tag.
The browser checks (GUARD-006..008) start switched off; set `LLMOPS_GUARD_BROWSER_RULES=true` on the server to turn them on. Set `LLMOPS_GUARD_SALT` on both the server and your app so a visitor's click timing and requests share one id.
You may need to tell your visitors or ask first, depending on where they live.
