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

## Deviations from ARCHITECTURE.md / contracts
(none yet)

## Open questions for the owner
(none yet)

## Ideas (not in scope, do not build)
(none yet)
