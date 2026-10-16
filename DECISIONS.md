# DECISIONS

## Log
Format: `date - phase - decision - reason`

- 2026-10-16 - pre-0 - No OpenTelemetry; own SDK + ingest server on Prometheus/Loki/PostgreSQL/Grafana - owner decision; docs state the stack openly.
- 2026-10-16 - pre-0 - GitHub Actions is the acceptance gate; owner does not run the stack locally - owner decision.
- 2026-10-16 - pre-0 - Server post-202 work uses in-process background tasks for v1 - single process meets the 2,000 events/s target; scaling deferred.
- 2026-10-16 - pre-0 - SQLite allowed only as a dev fallback behind the same SQLAlchemy URL - zero-setup local tests.
- 2026-10-16 - pre-0 - `track_llm` uses one OpenAI-compatible code path; groq/gemini/openai differ by config - less code.
- 2026-10-16 - pre-0 - CI uses a fake local OpenAI-compatible LLM server, never real keys - reproducible and free.

- 2026-10-16 - 0 - Version 0.1.0.dev0 from package metadata; `init()` fallback uses `Settings.model_construct()` (defaults, no validation) - guarantees no raise.
- 2026-10-16 - 0 - Repo root is llmops-toolkit/ (not the parent folder) - ci.yml checks pyproject.toml at root.
- 2026-10-16 - 0 - ci.yml: replaced job-level hashFiles() (invalid in GitHub Actions) with a `detect` job - workflow was rejected as invalid.
- 2026-10-16 - 1 - Host ports are env-configurable (LLMOPS_*_PORT) and bound to 127.0.0.1 - port 5432 was blocked on the dev machine.
- 2026-10-16 - 1 - ci_stack_check.py defaults to 127.0.0.1 and loads .env itself - a local node process on [::]:3000 shadowed `localhost`; CI step does not export .env.
- 2026-10-16 - 1 - Healthchecks use wget (busybox) for loki/prometheus/grafana and pg_isready for postgres - all verified healthy locally; server uses python urllib.

## Deviations from ARCHITECTURE.md / contracts
(none yet)

## Open questions for the owner
(none yet)

## Ideas (not in scope, do not build)
(none yet)
