# llmops-toolkit

Monitoring and quality checks for Python apps that call AI models, in plain words.
Two commands give you a screen that answers four questions: **Is my app OK? What should I fix
first? Where do my time and money go? Did my last change make answers better or worse?**

**Try the demo (made-up data, nothing to install):** https://aditya2oo4.github.io/llmops-toolkit/
(use its scenario menu to see a healthy app, an outage, a cost spike, a
quality drop, a silent app or a fresh install).

| Is my app OK right now? | Did my last change make answers better or worse? |
|---|---|
| ![Overview](docs/img/overview.png) | ![Quality](docs/img/quality.png) |
| **What should I fix first?** | **Where do my time and money go?** |
| ![Needs attention](docs/img/attention.png) | ![AI usage](docs/img/ai-usage.png) |

## Quick start

```bash
pip install "llmops-toolkit[cli,server]"
llmops up                 # PostgreSQL + the llmops server; open http://127.0.0.1:8765/
```
```python
import llmops_toolkit as lo

lo.init(service="my-app")  # URL and key: `llmops init` prints them for your project
lo.instrument_fastapi(app)  # or instrument_celery(app), track_llm(...), span(...)
```

The Setup screen shows the two lines with your server address and key filled in and turns
green when the first request arrives. `llmops demo` fills the screens with a sample app instead.
More in [docs/quickstart.md](docs/quickstart.md).

## Optional: Grafana for power users

```bash
llmops up --advanced      # adds Prometheus, Loki and Grafana with ready-made dashboards
```

The product screens need only PostgreSQL and the server. The advanced tools read the same data
(`/metrics` for Prometheus, logs pushed to Loki); the Advanced screen shows whether they run and
links to Grafana when it does.

## How it is built

Own Python SDK and ingest server (no OpenTelemetry), PostgreSQL for requests, AI calls, logs and
eval scores, and a React UI served by the server. Optional: Prometheus, Loki and Grafana. The SDK
never raises into or blocks your app: a bounded queue, a background thread, drop on overflow.

## For humans and AI agents
- Start here: `CLAUDE.md` -> `ARCHITECTURE.md` -> `docs/`; current state in `PROGRESS.md`
- Contracts (frozen): `docs/EVENT_CONTRACT.md`, `docs/METRICS.md`, `docs/UI_API.md`
- Build plan with automated acceptance checks: `docs/PHASES.md`, `docs/UI_PHASES.md`, `docs/CI_GATES.md`
