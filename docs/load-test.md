# Load test

How much traffic one llmops server keeps up with, measured with `scripts/load_test.py` in the `load` workflow
(Actions, `load`, Run workflow). Anyone can rerun it; the table lands in the run summary.

## Setup

- **Machine:** a standard GitHub Actions runner, `ubuntu-latest`: 4 vCPU, 16 GB RAM. The load generator runs on the
  same machine as the server and the database, so it competes with them for CPU.
- **Server:** one `llmops_server` process (one uvicorn worker), Python 3.12, PostgreSQL 16.4 in a container.
  Loki off. Default settings.
- **Traffic:** what the SDK sends for a FastAPI route that calls an LLM. Each app request is 5 events: a server
  span, a database span, an LLM span, the `llm` event and one log line. Many senders each post one batch a
  second (up to 250 events), like many app processes would. Each stage runs 60 s at a fixed rate.
- **Counted:** events the server accepted, ingest response time, rows that reached PostgreSQL (counted after the
  write queue drained), the Overview and Requests screen calls timed every 2 s during the stage, server CPU and
  memory.

## Results (2026-12-15, run 49535438135)

| events/s sent | accepted/s | app requests/s | ingest p50 / p95 / p99 | refused batches | stored | screens p50 / p95 | server CPU | server memory |
|---|---|---|---|---|---|---|---|---|
| 1,000 | 1,000 | 200 | 8 / 9 / 12 ms | 0 | all | 9 / 18 ms | 12 % | 110 MB |
| 2,000 | 2,000 | 400 | 8 / 10 / 20 ms | 0 | all | 11 / 27 ms | 22 % | 112 MB |
| 4,000 | 4,000 | 800 | 8 / 45 / 70 ms | 0 | all | 19 / 54 ms | 41 % | 115 MB |
| 8,000 | 7,617 | 1,523 | 16 / 149 / 184 ms | 92 of 1,920 | all accepted | 55 / 148 ms | 85 % | 167 MB |
| 12,000 | 7,333 | 1,467 | 13 / 146 / 184 ms | 1,120 of 2,880 | all accepted | 46 / 147 ms | 87 % | 171 MB |
| 16,000 | 6,921 | 1,384 | 16 / 155 / 186 ms | 2,179 of 3,840 | all accepted | 53 / 207 ms | 89 % | 172 MB |

CPU is a share of one core: the server is one Python process. An earlier run of the same test went up to 8,000
events/s with no refusals; the ceiling moves a little from run to run on shared runners.

## What it means

- **One server process keeps up with about 7,000 events a second**, about 1,400 requests a second of an app that
  calls an LLM on every request, or roughly 120 million such requests a day. Below that, nothing is refused and
  ingest answers in under 10 ms for most batches.
- **Nothing accepted is lost.** In every stage every accepted span and LLM call reached PostgreSQL, and the server
  counted no dropped rows.
- **Over capacity, the server says so instead of falling over:** it answers `429` with `Retry-After: 1` when its
  write queue is full. The SDK sends a refused batch again up to 3 times (after 0.5, 1 and 2 s), so a burst of a
  few seconds above the limit costs delay, not data; overload that lasts longer drops batches in the app (the SDK
  counts them), never inside the server. (This test does not retry, so it counts every refusal.)
- **The screens stay usable under load:** the heaviest screen calls stay under about 200 ms at p95 even at the
  limit.
- **The limit is one CPU core.** Past about 7,000 events a second, run more server processes against the same
  PostgreSQL (for example `uvicorn llmops_server.main:app --workers 4`, or several containers behind a load
  balancer): they share the database safely (advisory locks, batch de-duplication across processes, checked in CI
  by the `two-servers` job). This setup was not load-tested here.

## Not measured here

Loki and Prometheus (optional) were off; a slow PostgreSQL disk, a database on another machine, very large prompts
in log lines, and days of retained data (the screens read rollup tables, so they should stay fast, but this run
started with an empty database) are not covered.
