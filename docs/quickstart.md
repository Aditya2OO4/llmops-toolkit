# Quickstart

Status: Phase 1 (stack in a box). Instrumentation arrives in later phases.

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
