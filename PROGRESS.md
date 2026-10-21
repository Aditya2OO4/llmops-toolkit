# PROGRESS

Current phase: U6 in progress (owner said go 2026-10-21). Only the owner's "go" starts a phase.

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
| - | U5 AI usage | done | CI green on 3c56260 (ci + ui workflows); owner approved 2026-10-21 |
| - | U6 Quality and changes | in progress | |
| - | U7 Polish and simplify the default stack | todo | |

Next phase is chosen by `docs/UI_PHASES.md` Section 1 (U-phases and any not-yet-built backend phases they require).

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## Resume here (read only this section, the status table above and the file map)
- **State (2026-10-21):** U6 Quality and changes pushed, waiting for CI + owner approval. Working tree clean, Docker stack down.
- **Next:** U7 Polish and simplify the default stack, only after the owner says "go". Then backend Phase 15.
- **U7 brief (UI_PHASES, so the big docs need not be read):**
  - Build: loading, empty and error states for every screen; keyboard shortcuts (g then o/a/r/i/q); responsive audit at 320 / 390 / 768 / 1280;
    performance pass; Advanced page (PRODUCT_UX 5.8: open Grafana only if reachable, raw metrics endpoint, API docs, server version,
    component health; short, no marketing; still `Building` in `ui/src/routes.tsx`); README with demo link and screenshots; reduced-motion audit.
  - Compose profiles: default = postgres + llmops-server; `advanced` = prometheus + loki + grafana; `llmops up --advanced`;
    `scripts/ci_stack_check.py --mode core|advanced`. **Ask the owner before retiring any old trace page.**
  - Acceptance (CI): both stack modes pass; all budgets; axe on every screen x scenario x theme; no console errors; 200% zoom test;
    complete screenshot artifact; Lighthouse accessibility >= 95 and performance >= 90 on the mock build (if practical, otherwise report why).
  - Carried over from U6 review: the range switcher shows on Quality though Quality is not time-ranged (shell-wide; decide per screen).
    `/changes` has no screen reader yet (items carry no version field).
- **How to work cheaply:** do not read ARCHITECTURE / PRODUCT_UX / DESIGN_SYSTEM / UI_ARCHITECTURE in full; grep the section you need.
  Never read DECISIONS.md whole (47 KB): `grep -n "U6" DECISIONS.md` or read its last 30 lines. Use the file map instead of exploring.
  Run targeted tests locally; CI runs the full browser suite. Ask the owner to start Docker Desktop when a stack check is needed.
  The ui/ code has no Prettier config: files are hand-formatted at about 120 columns (do not run default Prettier).

## U6 sub-steps
- [x] server: models split (models_requests / models_ai / models_quality), `quality/versions`, `quality/compare`, `changes` (api_ui/quality.py, summary.changes)
- [x] UI: Quality screen (pickers, answer, checks table, cases that got worse), Overview vital "Compare versions", fixtures per case (mocks/scenarios/quality.ts)
- [x] tests: tests/test_ui_quality.py, golden checks, vitest, e2e/quality.spec.ts (+ axe 320-1280), shots
- [x] UI review (docs/ui-review/U6.md)
- [x] stack check `ci_ui6` (evals/ci/quality_u6.yaml, v1 then bad-v1, QUAL-001): all 4 OK on the Docker stack; ci_ui2 re-run OK
- [ ] CI green on the U6 commit + owner approval


## File map (read this instead of exploring; update it when files move)
- Server: `llmops_server/` - `main.py` (startup: migrate, backfill, retention + insights threads), `config.py` (LLMOPS_* settings),
  `db.py` (writer), `rollups.py` + `models_ui.py` (rollup/logs/insights tables), `migrations/versions/000N_*.py`.
- UI read API: `llmops_server/api_ui/` - `router.py` (endpoints), `models.py` + `models_requests.py` + `models_ai.py` + `models_quality.py` (frozen Pydantic shapes), `summary.py` (Overview, `changes()`), `requests.py` (Requests + story), `ai.py` (AI usage + series), `quality.py` (Quality versions + compare), `queries.py`; `llmops_server/trace_data.py` (one trace, shared with /ui/traces).
- Insights engine: `llmops_server/insights/` - `insights.yaml` (thresholds), `rules/{requests,ai,quality,apps}.py`, `templates.py` (wording),
  `store.py` (upsert/resolve/snooze), `evaluator.py` (thread).
- Contracts: `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/EVENT_CONTRACT.md`; OpenAPI `docs/ui-api/openapi.json` (`python scripts/export_ui_openapi.py`, then `cd ui && npm run gen:api`).
- UI: `ui/src/` - `routes.tsx`, `screens/` (Overview, Attention, Requests, RequestStory, AiUsage, Quality, Setup), `components/`, `copy/en.ts` (all strings), `api/` (client, mockClient, hooks),
  `mocks/scenarios/*.ts` (fixtures = golden examples in `docs/ui-api-examples/`, `npm run gen:examples`).
- Tests: `tests/test_ui_*.py`, `tests/test_insights_*.py` (+ `insights_helpers.py`); UI `ui/src/**/*.test.tsx`, `ui/e2e/*.spec.ts`, live `ui/e2e-live/*.spec.ts`.
- Stack checks: `scripts/ci_stack_check.py` -> `ci_phaseN.py`, `ci_ui0/2/3/4/5/6.py` (ci_ui6 uses `evals/ci/quality_u6.yaml`); CI in `.github/workflows/ci.yml`, `ui.yml`.
- Reviews: `docs/ui-review/U*.md`; decisions `DECISIONS.md` (newest at the end of the log section).

## Commands and local quirks
- Python: `.venv/Scripts/python -m pytest -q tests/<file>`; `.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .` before every push.
- UI (`cd ui`): `npm run typecheck && npm run lint && npm run lint:copy && npx vitest --run`; one spec: `npx playwright test e2e/<x>.spec.ts` (after `npm run build`);
  shots: `npx playwright test --grep @shots -g "shot <name>"` then look at `ui/shots/*.png`; goldens: `npm run gen:examples`; API types: `python scripts/export_ui_openapi.py && npm run gen:api`;
  live: `LLMOPS_PYTHON="<abs path>\.venv\Scripts\python.exe" npm run e2e:live`.
- Stack: `docker compose --env-file .env -f docker/docker-compose.yml --profile demo up -d --build --wait` (4-6 min, run in background), then one module:
  `.venv/Scripts/python -c "import sys; sys.path.insert(0,'scripts'); import ci_ui6, ci_lib; ci_ui6.run(); ci_lib.summary()"`; stop with `... down -v`.
- `.env` is git-ignored (copy of .env.ci + LLMOPS_POSTGRES_PORT=55432 because 5432 is blocked, Grafana on 3300). Use 127.0.0.1, not localhost (a node process owns :3000).
- Bash heredocs with quotes can break in this shell: write files with the Write tool. `gh` is not installed: the owner reports CI results.
- Commits `phase-U<n>: ...`, report in the CLAUDE.md format, then stop.
