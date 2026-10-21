# PROGRESS

Current phase: none - U5 done, waiting for "go" on U6. Only the owner's "go" starts a phase.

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
| - | U6 Quality and changes | todo | |
| - | U7 Polish and simplify the default stack | todo | |

Next phase is chosen by `docs/UI_PHASES.md` Section 1 (U-phases and any not-yet-built backend phases they require).

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## Resume here (read only this section, the status table above and the file map)
- **State (2026-10-21):** U5 AI usage done (3c56260, CI green, owner approved). Working tree clean, Docker stack down.
- **Next:** U6 Quality and changes, only after the owner says "go". Then U7 polish, then backend Phase 15.
- **U6 brief (spec excerpts, so the big docs need not be read):**
  - Build (UI_PHASES): version picker, VersionCompare with friendly check names and Better / Same / Worse verdicts, worst cases,
    "Test run" vs "Live sample" labels, Overview quality vital wired.
  - Acceptance (CI): two eval runs (the second deliberately worse); the screen shows "Worse" with the correct size of change; QUAL-001 appears in Needs attention.
  - Screen (PRODUCT_UX 5.6, `/apps/:app/quality`): pick two prompt versions (default newest vs previous); per check before/after 0-100,
    verdict Better / Same / Worse and the size of the change; "Cases that got worse" - click shows case id, input, output when content capture was on;
    friendly evaluator labels (glossary: faithfulness "Sticks to the sources", relevance "Answers the question", citation_present "Cites its sources",
    valid_json "Returns valid data", recall_at_k "Finds the right documents"); offline vs live labelled "Test run" / "Live sample".
  - API (UI_API, frozen): `GET /apps/{app}/quality/versions` (prompt versions with run counts and scores), `GET /apps/{app}/quality/compare?a=&b=`
    -> `{"a": {version, run_id, cases, kind}, "b": {...}, "checks": [{evaluator, label, a, b, change, verdict}], "worse_cases": [{case_id, evaluator, a, b, input, output, trace_id}]}`;
    verdict "same" = within +/- 2 points; input/output null unless content capture was on. `GET /apps/{app}/changes` (prompt version events for markers).
  - Reuse: `insights/templates.py` CHECKS (labels), `api_ui/queries.quality()` (Overview vital), `insights/data.latest_runs_by_version`, `run_means`.
    The eval pipeline's "bad" prompt versions already make a worse run (Phase 9 gate, `scripts/ci_phase9.py`). The Quality screen is still `Building` in `ui/src/routes.tsx`.
  - First step: split `llmops_server/api_ui/models.py` (295 lines, limit 300) before adding models.
- **How to work cheaply:** do not read ARCHITECTURE / PRODUCT_UX / DESIGN_SYSTEM / UI_ARCHITECTURE in full; grep the section you need.
  Never read DECISIONS.md whole (47 KB): `grep -n "U5" DECISIONS.md` or read its last 30 lines. Use the file map instead of exploring.
  Run targeted tests locally; CI runs the full browser suite. Ask the owner to start Docker Desktop when a stack check is needed.

## U5 sub-steps
- [x] server: `GET /apps/{app}/ai` (spend + usual, by model, by prompt version, expensive requests), `GET /apps/{app}/series` (all metrics, usual band, markers)
- [x] UI: AI usage screen (answer with comparison, cost chart with markers / usual band / numbers table, BarList x2, most expensive requests), mock fixtures consistent with Overview spend
- [x] tests: pytest, vitest, e2e (numbers, chart, hover, range, story link, axe), stack check `ci_ui5` (verified locally on the Docker stack)
- [x] UI review (docs/ui-review/U5.md)
- [x] CI green on the final U5 commit + owner approval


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

## Commands and local quirks
- Python: `.venv/Scripts/python -m pytest -q tests/<file>`; `.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .` before every push.
- UI (`cd ui`): `npm run typecheck && npm run lint && npm run lint:copy && npx vitest --run`; one spec: `npx playwright test e2e/<x>.spec.ts` (after `npm run build`);
  shots: `npx playwright test --grep @shots -g "shot <name>"` then look at `ui/shots/*.png`; goldens: `npm run gen:examples`; API types: `python scripts/export_ui_openapi.py && npm run gen:api`;
  live: `LLMOPS_PYTHON="<abs path>\.venv\Scripts\python.exe" npm run e2e:live`.
- Stack: `docker compose --env-file .env -f docker/docker-compose.yml --profile demo up -d --build --wait` (4-6 min, run in background), then one module:
  `.venv/Scripts/python -c "import sys; sys.path.insert(0,'scripts'); import ci_ui5, ci_lib; ci_ui5.run(); ci_lib.summary()"`; stop with `... down -v`.
- `.env` is git-ignored (copy of .env.ci + LLMOPS_POSTGRES_PORT=55432 because 5432 is blocked, Grafana on 3300). Use 127.0.0.1, not localhost (a node process owns :3000).
- Bash heredocs with quotes can break in this shell: write files with the Write tool. `gh` is not installed: the owner reports CI results.
- Commits `phase-U<n>: ...`, report in the CLAUDE.md format, then stop.
