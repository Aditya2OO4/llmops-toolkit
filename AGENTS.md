# AGENTS.md - hard rules for AI coding agents

## Rules
1. ARCHITECTURE.md and docs/ are the source of truth. They were read in full in Phase 0; since then read only the sections a task touches (CLAUDE.md "Session start").
2. Build strictly in the order of docs/PHASES.md. A phase is done only when its
   automated acceptance check passes in CI. Then stop and wait for "go".
3. Do NOT use the OpenTelemetry SDK or protocol. Use the event format in
   docs/EVENT_CONTRACT.md, `prometheus_client`, the Loki push API, PostgreSQL.
4. The public SDK API stays tiny: `init`, `instrument_fastapi`,
   `instrument_celery`, `track_llm`, `span`.
5. The SDK must never raise into or block the host app: bounded queue,
   background thread, drop on overflow. Test it with the server down.
6. Follow docs/METRICS.md exactly. No high-cardinality labels.
7. Every phase: tests, docs/quickstart.md updated, demo app still works,
   earlier CI gates still pass.
8. Config only via env vars / pydantic-settings. Provide `.env.example`.
   No secrets in git.
9. Python 3.10+, type hints, ruff, modules < 300 lines.
10. The event schema and metric names are contracts: change only with a
    version bump, tests and owner approval.
11. When unsure, ask one concise question with a recommendation. If the choice
    is minor and reversible, decide and log it in DECISIONS.md.
12. When stuck after two different attempts, stop and report: what you tried,
    the exact error, your hypothesis, two options and a recommendation.
13. Never claim something was verified unless you ran it. Say what ran where
    (sandbox vs CI).

## Known traps (check these yourself, do not assume)
- **Healthchecks:** confirm the tool exists inside each image (Loki images may
  lack curl; Prometheus, Grafana and Postgres differ). Prove it in CI.
- **"Healthy datasource"** means `GET /api/datasources/uid/<uid>/health`
  returns OK for EACH datasource, not just that three are listed.
- **Postgres from Grafana:** `sslmode: disable` in dev. The password comes from
  `.env`; compose must fail loudly if it is unset (`${VAR:?msg}`).
- **Prometheus** scrapes ONLY `llmops-server:8765` (plus its own self-scrape).
  Never add per-app targets.
- **Loki labels:** only `service`, `env`, `level`. trace_id goes in the log line.
- **Windows / Docker Desktop:** relative paths, named volumes for data, no
  bash-only scripts in project tooling (use Python).
- **Time:** events carry epoch seconds (float, UTC). Never naive local time.
- **Async:** `contextvars` must survive asyncio tasks; test it. Celery trace
  propagation uses task headers.
- **Metrics from events:** aggregate in-process with one module-level registry.
  Counters must not reset per batch.
- **Warnings:** never silence warnings globally without logging the reason in
  DECISIONS.md and an issue to revisit.
- **Make it exist first, optimize later,** but never loosen a frozen contract
  to move faster.

## UI track (2026-10-18)
14. UI work: use the `llmops-ui-design` skill while building and the `llmops-ui-review` skill before reporting.
    The product is an answer-first UI for beginners (`docs/PRODUCT_UX.md`). Do not turn it into a generic dashboard,
    and do not make Grafana the primary UI.
15. UI contracts: `docs/UI_API.md` (frozen after U0 approval), copy only in `ui/src/copy/en.ts`, tokens only from `tokens.css`.
16. Adoption rule: working backend code and green CI gates are never removed or rewritten for the UI track. Add, then simplify last (U7).

Traps
- GitHub Actions job-level `if:` cannot use `hashFiles`; gate optional jobs through a `detect` job.
- The SPA fallback at `/` must not shadow existing routes (`/v1`, `/api`, `/metrics`, `/healthz`, any existing trace page route).
- Look at screenshots with the Read tool; never claim a screen "looks right" without looking.
- Self-host fonts and scripts in the UI; no third-party CDNs.
17. Guard: never add blocking, rate limiting or challenge behavior. Raw IPs never leave the host app (SDK hashes); contract changes need owner approval + version bump.
