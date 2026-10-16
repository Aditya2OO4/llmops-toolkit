# llmops-toolkit

One-command monitoring + evaluation for LLM-powered Python backends: metrics,
logs, traces, LLM cost/latency and eval scores on one Grafana dashboard.

Own Python SDK and ingest server, built on Prometheus, Loki, PostgreSQL and
Grafana. It does not use OpenTelemetry (see `docs/why-not-otel.md` once Phase 15 lands).

```bash
pip install llmops-toolkit
llmops up
```
```python
import llmops_toolkit as lo

lo.init(service="my-app")
```

Status: pre-Phase 0. See `PROGRESS.md`.

## For humans and AI agents
- Start here: `CLAUDE.md` -> `ARCHITECTURE.md` -> `docs/`
- Contracts (frozen): `docs/EVENT_CONTRACT.md`, `docs/METRICS.md`
- Build plan with automated acceptance checks: `docs/PHASES.md`, `docs/CI_GATES.md`
