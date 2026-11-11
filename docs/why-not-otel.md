# Why not OpenTelemetry?

llmops-toolkit has its own small Python SDK, its own event format (`docs/EVENT_CONTRACT.md`) and its
own ingest server. It does not use the OpenTelemetry SDK, protocol (OTLP) or Collector. The data
lives in proven open-source tools: **PostgreSQL** (requests, AI calls, logs, eval scores),
optionally **Prometheus** (metrics, scraped from the server), **Loki** (logs) and **Grafana**
(dashboards). This page explains why, and what that choice costs.

## The problem we solve

A small team with a Python backend (FastAPI, Celery) that calls AI models wants answers: is the app
OK, what should I fix first, where do time and money go, did my last change make answers better or
worse. They want that in minutes, without learning an observability stack.

## What the OpenTelemetry route would mean here

| With OpenTelemetry | What we do instead |
|---|---|
| SDK + Collector + one backend per signal, each with its own config | One server and one URL (`LLMOPS_URL`) |
| Prometheus pulls: every new app needs scrape config | Apps push events; Prometheus (if used) scrapes only the llmops server |
| A generic telemetry schema with AI concepts added on top | AI-first events: tokens, cost, model, prompt version and eval score are core fields |
| Evals live outside telemetry | Eval scores travel the same pipeline and share the request's `trace_id` |
| You build the screens (dashboards, queries) | Screens that answer the four questions in plain words come with it |

OpenTelemetry is the right tool for many teams, especially ones that already run a Collector or a
vendor backend. This project is aimed at teams that do not, and want one install.

## What it costs (stated openly)

- **No ready-made instrumentation ecosystem.** We wrote thin integrations for FastAPI, Celery,
  httpx, SQLAlchemy and Redis, plus `track_llm` and `span`. Anything else needs a `span(...)`.
- **Python only.** There is no SDK for other languages; other services would have to post the
  JSON event format themselves.
- **No vendor-neutral export.** Data goes to this server only; there is no OTLP exporter.
- **One server process.** The alpha runs as a single server process; it does not scale out yet.

## Could it speak OpenTelemetry later?

Possibly, as an addition rather than a replacement: for example an OTLP receiver on the server
that maps spans into the same tables. That is not planned for the alpha.
