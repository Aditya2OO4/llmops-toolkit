# Quickstart

Status: Phase 4 (FastAPI + logs + dashboards). Celery and LLM instrumentation arrive later.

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
