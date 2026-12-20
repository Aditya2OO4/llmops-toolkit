# Changelog

All notable changes to this project are listed here. Versions follow [PEP 440](https://peps.python.org/pep-0440/);
until 1.0 any release may change behavior.

## Unreleased

### Added
- **App map: All code.** A switch on the App map, **What ran | All code**, lists every endpoint, background job,
  AI call, database and outside call found by reading your code, and marks the ones never seen running in the
  chosen range. Off until `LLMOPS_CODE_MAP_ROOT` points the server at your code. The code is read with Python's
  `ast` and never run, changed or uploaded; only names, file and line numbers and the first docstring line are
  shown. New endpoint `GET /api/v1/apps/{app}/code-map` (same sign-in rules as the others).
- **`llmops map scan DIR`** prints the same code map as JSON, without a server
  ([schema](docs/code-map.schema.json)).

## 0.2.0

Sign-in for the screens, a server image, published load test numbers, and examples for OpenAI, Anthropic
and LangChain apps. The event format and the SDK API are unchanged: apps on 0.1.x keep working with this server.

### Added
- **Examples for OpenAI, Anthropic and LangChain apps** in [examples/](examples/README.md): one small FastAPI
  file each, with the commands to run it.
- **Sign-in for the screens.** `llmops password` sets one shared password (only its scrypt hash is stored, in
  `.env`). Once set, everyone signs in, on the server's own computer too, and the server may listen on the
  network (`--host 0.0.0.0`). Without a password nothing changes: the screens answer only the computer the server
  runs on. `--print` shows the `.env` line for Docker, `--off` removes the password. Sign out is in the menu.
  Five wrong tries from one address within a minute make it wait.
- **Server image** on GitHub Container Registry: `ghcr.io/aditya2oo4/llmops-toolkit-server`, for amd64 and arm64,
  with an SBOM and signed build provenance. It runs as an unprivileged user and keeps its default SQLite file in
  the `/data` volume.
- **Load test** with published numbers ([docs/load-test.md](docs/load-test.md)): one server process keeps up with
  about 7,000 events a second on a 4-CPU machine with nothing lost, and answers `429` above that. Rerun it from
  Actions (`load`).

### Security
- GitHub Releases now carry a Sigstore signature (`.sigstore.json`) for the wheel and the sdist; `SECURITY.md`
  shows how to verify one.
- `SECURITY.md`: a direct link for private reports, response targets (first reply within 7 days) and how
  disclosure is agreed.

### Changed
- The screens are built with React 19, Vite 8 and TypeScript 6. Building them from source (`ui/`) now needs
  Node.js 22.12 or newer; the server image uses Node 24. Nothing changes for `pip install` users: the package
  ships the built screens.

## 0.1.1

No change to the SDK, the server or the event format: this release is about how the package is published.

### Security
- **Provenance on PyPI**: the files are uploaded by GitHub Actions with Trusted Publishing (no stored token), so
  PyPI shows where each file was built (this repo, `release.yml`, the tag). 0.1.0 was uploaded by hand and has none.
- `SECURITY.md`: how to report a vulnerability privately, and what a safe deployment looks like.
- Weekly Dependabot updates (minor and patch, grouped), Dependabot security alerts, CodeQL code scanning, secret
  scanning with push protection, and an OpenSSF Scorecard check with a README badge.

### Changed
- README: badges for the PyPI version, downloads per month, Python versions, license and OpenSSF Scorecard.

## 0.1.0

First public release. The project is still alpha (`Development Status :: 3 - Alpha`): it works end to end,
but expect rough edges and changes between versions. Nothing was uploaded before this version.

### Fixed
- **Online eval with raw HTTP clients**: when a tracked function receives the whole OpenAI-style request body
  (for example `json=payload` with `messages` inside), the question is now found, so the judge scores the call
  instead of skipping it silently; when no user message can be found the SDK now warns once.
- **Default judge model** is now `openai/gpt-oss-20b` on Groq (`LLMOPS_JUDGE_MODEL` to change it): Groq no longer
  serves `llama-3.3-70b-versatile`, so the old default answered 404 and no score was stored. Prices for Groq's
  `openai/gpt-oss-120b` and `openai/gpt-oss-20b` added to the price snapshot.

### Added
- **Byte budget for the SDK buffer** (`LLMOPS_QUEUE_MAX_BYTES`, default 32 MiB): a few huge events can no longer fill memory before the 10,000-event cap; the oldest are dropped.
- **Byte budget for the server queues** (`LLMOPS_WRITER_QUEUE_MAX_BYTES`, default 128 MiB; `LLMOPS_LOKI_QUEUE_MAX_BYTES`,
  default 64 MiB): large rows can no longer fill the server's memory before the row caps; at 90% ingest answers 429.
- **Built-in redaction of captured content**: with `LLMOPS_CAPTURE_CONTENT=true`, emails, bearer tokens, JWTs, API keys and card numbers in prompt, reply and SQL text, and in what the online-eval judge receives, are replaced by `[redacted]` (`LLMOPS_REDACT_BUILTIN=false` turns it off).
- **App map** (`/apps/<app>/map`, `g m`): how your app works. The steps your app actually took (endpoints, background jobs, AI calls,
  database lookups, calls to other apps), what started what, where time and money go, what is failing, and where each step lives in
  your code. Picture or list, ranked by time, cost or failures; each request step links to its place on the map and back.
- The SDK adds `code.function`, `code.file` (relative to the folder your app started in, never absolute) and `code.line` to each step,
  and `step.label` for a plain name you choose. `LLMOPS_CODE_LOCATION=off` turns the three code keys off.
- Event contract v1.2 (reserved span attributes) and `GET /api/v1/apps/{app}/map`; migration 0008.

### Added (everything else in this alpha)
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

### Fixed and hardened before the first release
- A database outage no longer drops accepted events (the server keeps the batch and answers 429 when its queue fills);
  one bad row no longer takes its batch with it; resent batches are stored once; `llmops backfill` keeps older history.
- Browser and network hardening: Host and Origin checks on the screens, a Content-Security-Policy on every HTML page,
  a public beacon key of its own, rate limits and budgets for click reports, no access log lines with visitor addresses.
- SDK: an invalid setting no longer discards the valid ones, service names are normalised, `init()` twice does not block,
  log redaction (`LLMOPS_REDACT_PATTERNS`, `LLMOPS_LOG_IGNORE_LOGGERS`), switches for the incoming/echoed trace header.
- Server: advisory locks around migrations and background jobs; run one server process per database.
- Retention deletes in chunks and also removes future-dated rows; a slow log store no longer makes ingest answer 429;
  webhooks connect to the address that passed the private-address check; `guard.js` can hide private page names (`data-pages`, `data-page`).
- The built screens are committed in `llmops_server/static`, so `pip install git+https://...` has the UI too (CI fails if the
  copy is stale). A server started without a UI build now logs a warning instead of silently answering 404 on `/`.
- The server warns at start-up when `LLMOPS_API_KEY` is short or copied from an example file.

### Known issues
- The UI and its read API have no login. Keep the server on 127.0.0.1 (the default).
