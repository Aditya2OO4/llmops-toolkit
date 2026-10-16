# Quickstart

Status: Phase 3 (SDK core). FastAPI/Celery/LLM instrumentation arrives in later phases.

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

lo.init(service="my-app", env="local")   # LLMOPS_URL / LLMOPS_API_KEY from env
with lo.span("retrieve_docs", attrs={"k": 5}):
    ...                                  # nested spans share one trace_id
```
Events are buffered (cap `LLMOPS_QUEUE_MAX`, default 10000; oldest dropped), batched every 1 s
or 200 events, gzipped, retried on 429/5xx, and flushed at interpreter exit. A dead server never
raises into or blocks your app. Set `LLMOPS_URL=` (empty) to disable sending.
Try it: `LLMOPS_API_KEY=... python examples/demo_app/sdk_demo.py`.
