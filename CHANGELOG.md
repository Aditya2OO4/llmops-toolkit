# Changelog

All notable changes to this project are listed here. Versions follow [PEP 440](https://peps.python.org/pep-0440/);
until 1.0 any release may change behavior.

## 0.1.0a1 (unreleased)

First public alpha.

### Added
- Python SDK: `init`, `instrument_fastapi`, `instrument_celery`, `track_llm`, `span`. It never raises
  into or blocks your app (bounded queue, background thread, drops on overflow).
- Ingest server with the product UI: Overview, Needs attention, Requests and the request story,
  AI usage, Quality and changes, Setup, Advanced; Guard (notify-only unusual-visitor findings) and
  alerts by email or webhook.
- Evals: `llmops eval run` / `compare` with a CI gate, LLM judge and RAG evaluators, online eval.
- `llmops server`: runs the server and UI from a pip install, no Docker, on 127.0.0.1
  (SQLite by default, PostgreSQL via `LLMOPS_DB_URL`).
- From the repository checkout: `llmops up` (Docker Compose: PostgreSQL + server; `--advanced` adds
  Prometheus, Loki, Grafana), `llmops demo`, `llmops init`, `llmops doctor`.

### Changed before the first release
- The CLI package is `llmops_cli` (it was a top-level `cli` package, which could clash with yours).
- The SDK's default `LLMOPS_URL` is `http://127.0.0.1:8765` (`localhost` resolves to IPv6 first on
  Windows). `init()` warns once when `LLMOPS_API_KEY` is empty.

### Known issues
- The UI and its read API have no login. Keep the server on 127.0.0.1 (the default).
- See the open items in the pre-release review: `docs/ui-review/FABLE-REVIEW-1.md`.
