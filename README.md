# llmops-toolkit

Monitoring and quality checks for Python apps that call AI models, in plain words.
Two commands give you a screen that answers four questions: **Is my app OK? What should I fix
first? Where do my time and money go? Did my last change make answers better or worse?**

**Try the demo (made-up data, nothing to install):** https://aditya2oo4.github.io/llmops-toolkit/
(use its scenario menu to see a healthy app, an outage, a cost spike, a
quality drop, a silent app or a fresh install).

| Is my app OK right now? | Did my last change make answers better or worse? |
|---|---|
| ![Overview](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/overview.png) | ![Quality](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/quality.png) |
| **What should I fix first?** | **Where do my time and money go?** |
| ![Needs attention](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/attention.png) | ![AI usage](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/ai-usage.png) |
| **How does my app work?** | |
| ![App map](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/map.png) | |

## Quick start

> **Alpha (0.2.0a1).** It works end to end, but expect rough edges and changes between versions.
> The server has no login yet: keep it on 127.0.0.1 (the default).

![A tour of the demo: Needs attention, Requests, App map, AI usage, Quality](https://raw.githubusercontent.com/Aditya2OO4/llmops-toolkit/main/docs/img/demo.gif)

```bash
pip install "llmops-toolkit[cli,server] @ https://github.com/Aditya2OO4/llmops-toolkit/releases/download/v0.2.0a1/llmops_toolkit-0.2.0a1-py3-none-any.whl"
llmops server             # the server and the screens at http://127.0.0.1:8765/ (no Docker needed)
```

(Not on PyPI yet: the wheel on the GitHub Release already contains the screens. Do not use
`pip install git+https://...`: that build has no UI.)

On first run `llmops server` writes a random API key to `.env` in the current folder and keeps its
data in a SQLite file there (`llmops-dev.db`). Open http://127.0.0.1:8765/: the Setup screen shows
the two lines for your app, with your key filled in, and turns green when the first request arrives.

```python
import llmops_toolkit as lo

lo.init(service="my-app")  # reads LLMOPS_API_KEY (and LLMOPS_URL, default http://127.0.0.1:8765)
lo.instrument_fastapi(app)  # or instrument_celery(app), track_llm(...), span(...)
```

Your app needs `LLMOPS_API_KEY` in its environment (copy it from the Setup screen or `.env`).
`llmops doctor` checks the key, the server and that events arrive.

**Keeping data for longer: PostgreSQL.** SQLite is fine for trying it out. For an app you keep
running, start PostgreSQL (one line with Docker) and point the server at it:

```bash
docker run -d --name llmops-postgres -e POSTGRES_USER=llmops -e POSTGRES_PASSWORD=change-me -e POSTGRES_DB=llmops -p 127.0.0.1:5432:5432 -v llmops-pg:/var/lib/postgresql/data postgres:16.4
LLMOPS_DB_URL=postgresql+psycopg://llmops:change-me@127.0.0.1:5432/llmops llmops server
```

**From the repository checkout** (not from pip): `llmops up` starts PostgreSQL and the server with
Docker Compose, and `llmops demo` fills the screens with a sample app. Both need the checkout
(`git clone`), because they use its `docker/` and `examples/` folders.
More in [docs/quickstart.md](https://github.com/Aditya2OO4/llmops-toolkit/blob/main/docs/quickstart.md).

## Why not Langfuse or Phoenix?

They are more mature and do more; use them if you need prompt management, datasets, other languages or a hosted
option. This is a learning-driven, lighter, self-hosted tool: plain-word answers first, one process and a SQLite
file to start, an App map, and an eval gate that fails CI with an exit code. It is not a replacement.
Details and trade-offs: [docs/why-not-langfuse-phoenix.md](https://github.com/Aditya2OO4/llmops-toolkit/blob/main/docs/why-not-langfuse-phoenix.md).

## Roadmap

Not built yet: a login for the screens, PyPI upload, more integrations. Ideas live in `DECISIONS.md`.

## Optional: Grafana for power users

```bash
llmops up --advanced      # from the checkout: adds Prometheus, Loki and Grafana with dashboards
```

The product screens need only the server and its database. The advanced tools read the same data
(`/metrics` for Prometheus, logs pushed to Loki); the Advanced screen shows whether they run and
links to Grafana when it does.

## How it is built

Own Python SDK and ingest server (no OpenTelemetry, [why](https://github.com/Aditya2OO4/llmops-toolkit/blob/main/docs/why-not-otel.md)), PostgreSQL
(or SQLite to try it out) for requests, AI calls, logs and eval scores, and a React UI served by the server. Optional: Prometheus, Loki and Grafana. The SDK
never raises into or blocks your app: a bounded queue, a background thread, drop on overflow.

Changes per version: [CHANGELOG.md](https://github.com/Aditya2OO4/llmops-toolkit/blob/main/CHANGELOG.md).

## For humans and AI agents
- Start here: `CLAUDE.md` -> `ARCHITECTURE.md` -> `docs/`; current state in `PROGRESS.md`
- Contracts (frozen): `docs/EVENT_CONTRACT.md`, `docs/METRICS.md`, `docs/UI_API.md`
- Build plan with automated acceptance checks: `docs/PHASES.md`, `docs/UI_PHASES.md`, `docs/CI_GATES.md`
