# Quickstart

Status: Phase 5 (Celery + infra spans). LLM tracking and evals arrive later.

```bash
python -m venv .venv
pip install -e ".[dev,cli,server,eval]"
llmops version
```

```python
import llmops_toolkit as lo

lo.init(service="my-app", env="local")  # never raises; reads LLMOPS_* env vars
```

Copy `.env.example` to `.env` and adjust. All configuration is via `LLMOPS_*` env vars.

## Start the local stack (needs Docker)
```bash
cp .env.example .env        # set LLMOPS_POSTGRES_PASSWORD and LLMOPS_GRAFANA_ADMIN_PASSWORD
llmops up                   # Postgres, Prometheus, Loki, Grafana, ingest server
python scripts/ci_stack_check.py   # verifies every service and datasource
llmops down                 # add -v to delete data
```
Grafana: http://127.0.0.1:3000 (user `admin`). Ingest server: http://127.0.0.1:8765.
If a host port is taken, set `LLMOPS_POSTGRES_PORT`, `LLMOPS_GRAFANA_PORT`, `LLMOPS_SERVER_PORT`,
`LLMOPS_PROMETHEUS_PORT` or `LLMOPS_LOKI_PORT` in `.env`.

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
Events are buffered (cap `LLMOPS_QUEUE_MAX`, default 10000; oldest dropped), batched every 1 s
or 200 events, gzipped, retried on 429/5xx, and flushed at interpreter exit. A dead server never
raises into or blocks your app. Set `LLMOPS_URL=` (empty) to disable sending.
Try it: `LLMOPS_API_KEY=... python examples/demo_app/sdk_demo.py`.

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
- Each response carries `x-llmops-trace: <trace_id>-<span_id>`; an incoming header continues that trace.
- `/healthz`, `/health` and `/metrics` are not traced (pass `exclude_paths=` to change).
- Log records become `log` events with the request's `trace_id` (set `LLMOPS_CAPTURE_LOGS=false`
  to disable, `LLMOPS_LOG_LEVEL` for the minimum level; the SDK's own logs are never forwarded).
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
- Prefork workers are supported: the SDK restarts its sender thread after `fork()`.
- Install extras: `pip install "llmops-toolkit[celery]"`.
- Demo: `llmops up --demo` adds Redis and a demo worker; then run the demo API (see above) and open
  `/enqueue/5`. Set `LLMOPS_REDIS_PORT` if 6379 is taken.
