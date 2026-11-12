# UI build phases (adopting the UI track into an existing repo)

Same rules as `docs/PHASES.md`: one phase at a time, only "go" starts a phase, every acceptance check is automated in CI and
prints evidence, earlier gates keep running. UI phases are prefixed **U**.

## 0. Starting point: audit first, no code
The backend phases were built before this UI track existed. Do NOT redo, delete or "improve" working backend code.
The first deliverable is **U-audit**: write `docs/ui-review/adoption-audit.md` containing

1. Which backend phases are done per `PROGRESS.md`, and the CI run that proved each.
2. For each item below: exists / partly / missing, with file paths:
   compose profiles; rollup tables; a logs table in Postgres; a server-rendered trace page and its route; Grafana dashboards;
   `scripts/ci_stack_check.py` and its modes; the existing CI job names; the Docker image for `llmops-server`;
   the real table and column names for spans, LLM calls, tasks, eval scores, logs; the routes the server already serves.
3. Conflicts between the existing code and `docs/PRODUCT_UX.md`, `UI_API.md`, `UI_ARCHITECTURE.md`, `INSIGHTS.md` (quote both sides).
4. Proposed U0 scope, the migration/backfill plan, and the risks (what could break the green CI).
Then STOP and wait for "go". No code in U-audit.

## 1. Order
Each U-phase lists the backend phases it `requires`. **If a required backend phase is not done yet, do that backend phase first**
(numeric order of `docs/PHASES.md`), then the U-phase. Backend phases already done are skipped.

| Step | Phase | requires | Why here |
|---|---|---|---|
| 1 | U-audit | none | map these docs onto what exists |
| 2 | U0 Foundations | 2, 4 | scaffold, rollups, read API skeleton, mock mode, Pages demo |
| 3 | U1 Setup and first run | 2, 3 | first thing every user sees |
| 4 | U2 Overview | 4 | the 5-second answer |
| 5 | U3 Needs attention (insights engine) | 4; 5, 6, 8 for their rules | |
| 6 | U4 Requests and request story | 7 | |
| 7 | U5 AI usage | 6 | |
| 8 | U6 Quality and changes | 8, 9, 10 | |
| 9 | U7 Polish and simplify the default stack | all other backend phases | |

Remaining backend phases (5-15 not yet done) slot in wherever a `requires` column demands them, otherwise after U2.
The owner approves each phase after a green CI run and a look at the screenshots or the Pages demo.

## 2. Phases

### U0 - Foundations  (additive; nothing existing is removed)
**Build:**
- Alembic migrations for `minute_rollups`, `route_rollups`, `model_rollups` and a Postgres `logs` table (dual-write next to the existing log path),
  filled at ingest, plus an idempotent **backfill** from existing raw data (`llmops backfill`, also runs automatically if rollups are empty).
- `/api/v1` skeleton: `/apps`, `/setup/status`, `/apps/{app}/summary` (real data, minimal).
- `ui/` scaffold: tokens, global styles, app shell (rail, app switcher, range switcher, theme toggle, mobile tab bar), copy module, API client,
  mock client with all seven scenarios for the endpoints that exist so far, the `npm run` scripts
  (`dev`, `dev:mock`, `build`, `typecheck`, `lint`, `lint:copy`, `test`, `size`, `e2e`, `shots`, `gen:api`) and `scripts/check-copy.mjs`.
- The server serves the built UI at `/` with single-page-app fallback that does NOT shadow any existing route; the Dockerfile builds the UI (multi-stage).
- `.github/workflows/ui.yml` (provided) runs the UI jobs; the existing `ci.yml` is not rewritten.
**Acceptance (CI):** every pre-existing job and gate still passes unchanged; `ui`, `ui-e2e`, `pages` jobs green; the stack job proves `/` returns the UI HTML,
`/api/v1/apps` returns 200 and the old routes still respond; after backfill, rollup totals equal raw-table totals within 0.1%;
screenshot artifact has the shell in 2 themes x 3 widths; axe clean; bundle budget respected; Pages demo URL printed in the job summary.

### U1 - Setup and first run
**Build:** Setup screen per `docs/PRODUCT_UX.md` Section 6: three steps, snippet with prefilled URL and key (FastAPI / Celery / Plain Python tabs),
live detection via `/setup/status` polling, "Connected" state, 60-second troubleshooting state; Overview redirects to Setup when no events exist.
**Acceptance (CI):** e2e on an empty database redirects to `/setup`; posting one event with the key flips the page to Connected within 5 s;
troubleshooting state appears when nothing arrives (simulated clock); axe clean; screenshots for all four states.

### U2 - Overview
**Build:** Verdict, Pulse, four Vitals, top attention list (empty until U3), recent changes, all scenario fixtures, range switching.
Real `summary` endpoint with real values from rollups.
**Acceptance (CI):** per-scenario e2e asserts the verdict text, vital values and the Pulse text summary; real-stack test generates demo traffic
(including failures) and asserts summary numbers match database counts within 1%; 5-second-test notes in `docs/ui-review/U2.md`; budgets and axe pass.

### U3 - Needs attention (insights engine v1)
**Build:** evaluator service, rules from `docs/INSIGHTS.md` (rules whose `requires` phase is missing stay disabled), `insights` table,
`/insights` and snooze endpoints, Attention screen with detail, evidence chips, "How we decided", resolved tab, Overview top-3 wired in.
**Acceptance (CI):** unit tests for every enabled rule (all cases in INSIGHTS Section 6); stack test induces failures through the demo app and
asserts ERR-001 appears within 2 minutes and auto-resolves after recovery; scenario fixtures produce the exact expected findings; screenshots reviewed.

### U4 - Requests and request story
**Build:** Requests list (Failed / Slowest / Recent), `GET /api/v1/requests/{trace_id}`, request story screen with headline sentence, step timeline,
inline logs, tokens and cost, "Details". Reuse the data logic of any existing trace page; do not duplicate queries.
**Acceptance (CI):** e2e opens a known trace and asserts the headline sentence and AI share within 1% of the seeded value; logs appear at the right offsets;
Details shows raw spans; keyboard-only path from an Attention item to its request story works.

### U5 - AI usage
**Build:** cost today with comparison, cost over time with change markers, by-model and by-prompt-version BarLists, most expensive requests.
**Acceptance (CI):** fake-LLM demo traffic across two models and two prompt versions; numbers on screen equal database sums; markers appear at version changes.

### U6 - Quality and changes
**Build:** version picker, VersionCompare with friendly check names and Better / Same / Worse verdicts, worst cases,
"Test run" vs "Live sample" labels, Overview quality vital wired.
**Acceptance (CI):** CI runs two eval runs (the second deliberately worse); the screen shows "Worse" with the correct size of change; QUAL-001 appears in Needs attention.

### U7 - Polish and simplify the default stack
**Build:**
- Loading, empty and error states for every screen; keyboard shortcuts (g then o/a/r/i/q); responsive audit at 320 / 390 / 768 / 1280;
  performance pass; Advanced page; README with demo link and screenshots; reduced-motion audit.
- **Compose profiles:** default = postgres + llmops-server; `advanced` = prometheus + loki + grafana; `llmops up --advanced`;
  `scripts/ci_stack_check.py --mode core|advanced`. Ask the owner before retiring any old trace page.
**Acceptance (CI):** both stack modes pass; all budgets; axe on every screen x scenario x theme; no console errors; 200% zoom test;
complete screenshot artifact; Lighthouse accessibility >= 95 and performance >= 90 on the mock build (if practical, otherwise report why).

## Track A: App map (design in docs/APP_MAP.md; ships as 0.2.0 after the PyPI alpha, owner decision D6)
Sub-steps A0 (contracts and fixtures) -> A1 (SDK records where a step lives) -> A2 (steps and rollups at ingest) -> A3 (arrows and the real
`/map`) -> A4 (screen, list view, states) -> A5 (picture view) -> A6 (connections, live proof, docs); A7 (explain this step) is skipped
for now. A0 and A1 were built one by one (CI green); A2-A6 were built in one go on 2026-11-12 at the owner's request (CI pending). Review: docs/ui-review/A.md.

## After U7 (owner decides when): G0 server-side rules, G1 browser timing beacon (new "interaction" event type), G2 combined signals + measured false-positive report, G3 notifications. Spec: docs/GUARD.md. Each needs its own "go".
