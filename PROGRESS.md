# PROGRESS

Current phase: U5 in progress (owner said go 2026-10-21). Only the owner's "go" starts a phase.

| Phase | Status | CI evidence / notes |
|---|---|---|
| 0 Skeleton | done | CI green (unit 3.10/3.11/3.12); owner confirmed |
| 1 Stack in a box | done | CI green; owner confirmed |
| 2 Contract + ingest | done | CI green; owner confirmed |
| 3 SDK core | done | CI green on dad9f71 (e7ed8e3 red only for ruff format); owner confirmed |
| 4 FastAPI + logs + dashboards | done | CI green on 5299aaa; owner confirmed |
| 5 Celery + infra spans | done | CI green on 7ae94a5; owner confirmed (8 s queue poll accepted) |
| 6 LLM layer | done | CI green on 3955528; owner confirmed |
| 7 Trace page | done | CI green on ea6a540; owner confirmed |
| 8 Eval core | done | CI green on 617cbae; owner confirmed |
| 9 Judge + RAG evals + gate | done | CI green on 24d5215; owner confirmed |
| 10 Eval -> dashboard | done | CI green on 8ac13ed; owner confirmed |
| 11 CLI | done | CI green on 7e27e0b (unit, stack, cli); owner confirmed |
| 12 Online eval | done | CI green on 3eb9207; owner confirmed |
| 13 Prove generality | done | CI green on b204efc; owner confirmed (example services, not the real repos) |
| 14 Prod story | done | CI green on 8d120e1 (prod job); owner approved 2026-10-20 |
| 15 Polish | todo | |
| - | U-audit Adoption audit (no code) | done | docs/ui-review/adoption-audit.md; owner said go 2026-10-18 |
| - | U0 UI foundations | done | CI green on 8d120e1 (ci: unit, stack, cli, prod; ui: ui, ui-e2e, pages); owner approved 2026-10-20 |
| - | U1 Setup and first run | done | CI green on e8e907c (ui, ui-e2e, ui-live, pages); owner approved 2026-10-20 |
| - | U2 Overview | done | CI green on 2a35975 (ci + ui workflows); owner approved 2026-10-21 |
| - | U3 Needs attention (insights engine) | done | CI green on bf19a9d (ci + ui workflows); owner approved 2026-10-21 |
| - | U4 Requests and request story | done | CI green on afb490e (ci + ui workflows); owner approved 2026-10-21 |
| - | U5 AI usage | in progress | see sub-steps below |
| - | U6 Quality and changes | todo | |
| - | U7 Polish and simplify the default stack | todo | |

Next phase is chosen by `docs/UI_PHASES.md` Section 1 (U-phases and any not-yet-built backend phases they require).

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## U5 sub-steps
- [x] server: `GET /apps/{app}/ai` (spend + usual, by model, by prompt version, expensive requests), `GET /apps/{app}/series` (all metrics, usual band, markers)
- [x] UI: AI usage screen (answer with comparison, cost chart with markers / usual band / numbers table, BarList x2, most expensive requests), mock fixtures consistent with Overview spend
- [x] tests: pytest, vitest, e2e (numbers, chart, hover, range, story link, axe), stack check `ci_ui5` (verified locally on the Docker stack)
- [x] UI review (docs/ui-review/U5.md)
- [ ] CI green on the final U5 commit + owner approval

## U4 sub-steps
- [x] server: shared trace loader (`trace_data.py`, also used by /ui/traces), `GET /apps/{app}/requests` (failed/slowest/recent, route, range), `GET /requests/{trace_id}` (story)
- [x] UI: Requests (tabs, table, route filter, show more, empty states), Request story (headline, AI share, steps with bars, inline logs, tokens and cost, Details with raw spans), mock fixtures with rows + stories
- [x] tests: pytest (story, list, validation), vitest, mock e2e (known story, logs, keyboard path, axe), live e2e (seeded story), stack check `ci_ui4` (verified locally on the Docker stack)
- [x] UI review rounds (docs/ui-review/U4.md)
- [x] CI green on afb490e + owner approval (2026-10-21)

## U3 sub-steps
- [x] server: `insights` table (migration 0003), rules from INSIGHTS.md in `llmops_server/insights/` (insights.yaml thresholds), evaluator thread (60 s), store (upsert by fingerprint, auto-resolve after 10 quiet min, snooze 24 h + re-appear on escalation)
- [x] API: `/apps/{app}/insights?status=`, `POST .../snooze`; summary verdict + top 3 from findings; `/apps` state from findings
- [x] UI: Needs attention screen (Open / Resolved tabs, item detail, evidence chips, "How we decided", snooze, snoozed group), Overview top-3 + verdict count + nav badge wired in, mock fixtures with findings
- [x] tests: unit per enabled rule (INSIGHTS 6 cases), store behaviour, API, scenario fixtures -> exact findings; vitest + e2e + axe; shots
- [x] stack check `ci_ui3`: failures through the demo app -> ERR-001 within 2 min -> recovery -> auto-resolved (verified locally on SQLite; CI runs it on Postgres)
- [x] UI review rounds (docs/ui-review/U3.md)
- [x] CI green on bf19a9d (2026-10-21)
- [x] owner approval (2026-10-21)

## U2 sub-steps
- [x] Overview: verdict, Pulse (60 ticks, dots for failing, gaps for silence, text summary, Slow/Failing key), four vitals with comparisons
- [x] attention list (top 3 with evidence links; empty until U3), recent changes, little-data wording, "Not measured yet" quality
- [x] summary endpoint already real from rollups (U0); unchanged
- [x] tests: vitest (formats, vitals, Pulse), e2e per scenario (verdict, vital values, Pulse summary), evidence link, range switch
- [x] stack check `ci_ui2`: demo traffic with failures, summary = database within 1% (verified locally on SQLite; CI runs it on Postgres)
- [x] UI review rounds 1-2 and 5-second test (docs/ui-review/U2.md)
- [x] CI green on 2a35975 + owner approval (2026-10-21)

## U1 sub-steps
- [x] Setup screen: answer + three steps, CodeSnippet (copy), FastAPI / Celery / Plain Python tabs, URL + key prefilled
- [x] live detection (poll 2 s), Connected state + Open overview, 60 s "things to check" state, server-unreachable state
- [x] Overview -> Setup when nothing has arrived (fresh answer only; fixed a stale-cache bounce)
- [x] tests: vitest (snippets, tabs, copy, setup), mock e2e (states, simulated clock, keyboard, axe 3 states x 2 themes x 3 widths), shots (4 states)
- [x] live e2e on an empty database (`ui-live` job): / -> /setup, one event -> Connected within 5 s (local: 2.5 s)
- [x] UI review rounds 1-2 (docs/ui-review/U1.md)
- [x] CI green on e8e907c + owner approval (2026-10-20)

## U0 sub-steps
- [x] migration 0002: minute/route/model rollups + Postgres logs table; rollups written at ingest (dedupe-safe)
- [x] backfill (startup when empty, `llmops backfill`), retention for logs (7 d) and rollups (90 d)
- [x] /api/v1: apps, setup/status, apps/{app}/summary; error shape; OpenAPI export + contract tests
- [x] UI served at / (404-fallback, old routes untouched, CSP); Dockerfile multi-stage
- [x] ui/ scaffold: tokens, shell, copy, API + mock client, 7 scenarios, lint:copy, check-tokens, vitest, e2e + axe, shots
- [x] UI review round 1 + 2 (docs/ui-review/U0.md)
- [x] CI green on 8d120e1 (`ci`: unit, stack incl. ci_ui0, cli, prod; `ui`: ui, ui-e2e, pages); Pages demo live
- [x] owner approval (2026-10-20)

## Phase 14 sub-steps
- [x] alert rules (error spike, cost spike, score drop, server down), loaded in dev + prod
- [x] retention job (server thread + `python -m llmops_server.retention --once`)
- [x] Caddy (TLS, public paths only), docker-compose.prod.yml, prod Loki config, .env.prod.example
- [x] unit tests (retention, compose/Caddy/rules lint)
- [x] ci.yml `prod` job + scripts/ci_prod_check.py; docs/prod-deploy.md
- [x] CI green on the final phase-14 commit (8d120e1, prod job) + owner approval (2026-10-20)

## File map (read this instead of exploring; update it when files move)
- Server: `llmops_server/` - `main.py` (startup: migrate, backfill, retention + insights threads), `config.py` (LLMOPS_* settings),
  `db.py` (writer), `rollups.py` + `models_ui.py` (rollup/logs/insights tables), `migrations/versions/000N_*.py`.
- UI read API: `llmops_server/api_ui/` - `router.py` (endpoints), `models.py` (frozen Pydantic shapes), `summary.py` (Overview), `requests.py` (Requests + story), `ai.py` (AI usage + series), `queries.py`; `llmops_server/trace_data.py` (one trace, shared with /ui/traces).
- Insights engine: `llmops_server/insights/` - `insights.yaml` (thresholds), `rules/{requests,ai,quality,apps}.py`, `templates.py` (wording),
  `store.py` (upsert/resolve/snooze), `evaluator.py` (thread).
- Contracts: `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/EVENT_CONTRACT.md`; OpenAPI `docs/ui-api/openapi.json` (`python scripts/export_ui_openapi.py`, then `cd ui && npm run gen:api`).
- UI: `ui/src/` - `routes.tsx`, `screens/` (Overview, Attention, Requests, RequestStory, AiUsage, Setup), `components/`, `copy/en.ts` (all strings), `api/` (client, mockClient, hooks),
  `mocks/scenarios/*.ts` (fixtures = golden examples in `docs/ui-api-examples/`, `npm run gen:examples`).
- Tests: `tests/test_ui_*.py`, `tests/test_insights_*.py` (+ `insights_helpers.py`); UI `ui/src/**/*.test.tsx`, `ui/e2e/*.spec.ts`, live `ui/e2e-live/*.spec.ts`.
- Stack checks: `scripts/ci_stack_check.py` -> `ci_phaseN.py`, `ci_ui0/2/3/4/5.py`; CI in `.github/workflows/ci.yml`, `ui.yml`.
- Reviews: `docs/ui-review/U*.md`; decisions `DECISIONS.md` (newest at the end of the log section).

## Resume notes (checkpoint 2026-10-16, end of session)
- State: phases 0-8 done and green in CI (last phase commit 617cbae). Working tree clean, stack torn down.
- Next: Phase 9 - LLM-as-judge (faithfulness, relevance; rubric version + judge model + prompt hash stored),
  retrieval evaluators (recall_at_k, context_precision), `llmops eval compare`, non-zero exit on regression
  vs baseline; CI runs baseline then a degraded prompt (demo pipeline: prompt versions starting with "bad")
  and must see the gate FAIL. Judge calls go to the fake LLM (`fake/fake-judge` already in prices.json).
- Hooks already in place for Phase 9: eval results JSON in `.llmops/evals/<dataset>/<run_id>.json`
  (baseline source), `llmops_toolkit/eval/evaluators/registry.py` (`@evaluator`), `cli/eval_cmd.py`.
- How to resume: read CLAUDE.md, then this file and DECISIONS.md; set up `.venv` with
  `pip install -e ".[dev,cli,server,eval,celery]"`; run the stack with
  `docker compose --env-file .env -f docker/docker-compose.yml --profile demo up -d --build --wait`
  and `python scripts/ci_stack_check.py` (one module per phase in scripts/ci_phaseN.py).
- Local machine notes: `.env` is git-ignored (copy of .env.ci + `LLMOPS_POSTGRES_PORT=55432`, port 5432 is
  blocked); a local node process listens on [::]:3000, so scripts use 127.0.0.1; Docker Desktop rebuilds are
  slow (~4-6 min), run the stack check in the background.
- Process: checkpoint commits `phase-N: wip ...` during a phase; a green run on a wip commit is NOT the
  phase result - the final phase commit's run is. Run `ruff format --check` before every push.

