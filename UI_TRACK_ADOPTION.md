# UI track adoption - instructions for the agent working in the EXISTING repo

The backend was built before this UI track was designed. This package is **additive**. Your job is to adopt it without
breaking anything that is already green. You have read access to the real code; the author of these docs did not, so
the first step is an audit, not code.

## Owner: paste this into Claude Code
```
I attached ui-track.zip. Unzip it into the repo root WITHOUT overwriting any existing file (if a path already exists, stop and tell me).
Then read UI_TRACK_ADOPTION.md and follow it exactly. Do not write any application code yet.
Phase 1 of this task is the audit (docs/ui-review/adoption-audit.md) and the doc edits it lists. Then stop and wait for "go".
I will not run anything locally; GitHub Actions and the Pages demo are my acceptance gate.
```

## Files in this package (unzip into the repo root; never overwrite existing files)
```
docs/PRODUCT_UX.md  docs/DESIGN_SYSTEM.md  docs/UI_API.md  docs/UI_ARCHITECTURE.md  docs/INSIGHTS.md  docs/UI_PHASES.md
.claude/skills/llmops-ui-design/SKILL.md   .claude/skills/llmops-ui-review/SKILL.md
.github/workflows/ui.yml                   UI_TRACK_ADOPTION.md
```
If any of these paths already existed with different content, stop and report instead of overwriting.

## Steps
1. **Read** in this order: `PRODUCT_UX.md`, `DESIGN_SYSTEM.md`, `UI_ARCHITECTURE.md`, `UI_API.md`, `INSIGHTS.md`, `UI_PHASES.md`, both `SKILL.md` files.
2. **Audit** (no code). Write `docs/ui-review/adoption-audit.md` with exactly the four items listed in `docs/UI_PHASES.md` Section 0.
   Be specific: file paths, table names, route names, CI job names, which phases `PROGRESS.md` marks done and their CI evidence.
   Quote any conflict between existing code and the UI docs. Do not smooth over disagreements.
3. **Apply the doc edits** in "Exact text blocks" below, using Edit/append. Preserve all existing content. Do not rewrite whole files.
4. **CI check.** Open the existing `.github/workflows/ci.yml`. Do NOT rewrite it. Only if a job-level `if:` uses `hashFiles(...)` (not allowed by GitHub),
   gate that job through a small `detect` job as `ui.yml` does, and log the fix in `DECISIONS.md`. Confirm `ui.yml` exists and is syntactically valid.
5. **Skills.** Confirm both skills are present at `.claude/skills/<name>/SKILL.md` and appear when typing `/`. Run `/reload-skills` if needed.
6. **Report** in the standard end-of-phase format (see `CLAUDE.md`): built, evidence (what ran where), files changed, decisions, risks, next phase plan
   (which U-phase or backend phase is next according to `docs/UI_PHASES.md` Section 1). Then **stop** and wait for "go".

## Exact text blocks to apply

### A. `CLAUDE.md` - add to the read order (after the existing items) and append a section
Add to the read order:
```
- `docs/PRODUCT_UX.md` - what the product UI is and why (principles P1-P10)
- `docs/DESIGN_SYSTEM.md`, `docs/UI_ARCHITECTURE.md`, `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/UI_PHASES.md` - UI build details and phase order
```
Add to the precedence statement: `UI_API.md` is a frozen contract like `EVENT_CONTRACT.md`; `PRODUCT_UX.md` principles outrank visual preferences.
Append:
```
## UI work
- The product is an answer-first UI for beginners, not a Grafana skin. Read `docs/PRODUCT_UX.md` before touching `ui/`.
- Skills in `.claude/skills/`: **llmops-ui-design** (use while building any UI) and **llmops-ui-review** (run before reporting a UI phase;
  it renders screenshots and you must look at them). Invoke them by name if they do not trigger on their own.
- The owner reviews UI through the GitHub Pages demo (mock data, all scenarios) and the `ui-screenshots` CI artifact.
- Order of work mixes backend and U-phases: follow `docs/UI_PHASES.md` Section 1. Existing working backend is not rewritten.
- UI commands (once `ui/` exists): `cd ui && npm ci && npm run dev:mock`;
  full check: `npm run typecheck && npm run lint && npm run lint:copy && npm test -- --run && npm run build && npm run e2e && npm run shots`.
```

### B. `AGENTS.md` - append rules and traps
```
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
```

### C. `ARCHITECTURE.md` - append at the end
```
## Appendix: Product UI (added 2026-10-18)
The product is an answer-first UI built by us (purpose-built React app served by `llmops-server` at `/`, reading a read API at `/api/v1`
backed by PostgreSQL rollups). Grafana remains available as an advanced view. Where this file says Grafana is the UI, the UI docs take
precedence: `docs/PRODUCT_UX.md`, `docs/UI_ARCHITECTURE.md`, `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/UI_PHASES.md`.
Existing backend behavior and contracts (`docs/EVENT_CONTRACT.md`, `docs/METRICS.md`) are unchanged.
```

### D. `docs/PHASES.md` - append (conditional, additive)
```
## Amendments (2026-10-18, UI track) - additive; they never remove working code
- Phase 1 compose: unchanged until U7, which introduces profiles (core / advanced) behind CI that tests both modes.
- Phase 2 ingest: ingest contract unchanged. U0 adds rollup tables (with backfill) and a Postgres copy of logs, written in the same batched write.
- Phases 4 and 10 Grafana dashboards: leave as built; no further polish. The product UI is the primary view; Grafana is linked from Advanced.
- Phase 7 trace page: stays as built. U4 builds the product's request story and `GET /api/v1/requests/{trace_id}`; U7 asks the owner whether to retire the old page.
- Phases 11, 14, 15 (if not yet built): CLI also gets `llmops backfill` (U0) and `llmops up --advanced` (U7); Phase 14 covers UI auth (`LLMOPS_UI_AUTH=password`, **Not built** (alpha, owner decision D4, 2026-11-11));
  the published Docker image includes the UI build.
- Build order across backend and UI phases: `docs/UI_PHASES.md` Section 1.
```

### E. `docs/CI_GATES.md` - append
```
## UI gates (2026-10-18)
The UI track has its own workflow, `.github/workflows/ui.yml`, so the existing backend workflow is untouched. Jobs:
`detect` (gates on `ui/package.json`), `ui` (typecheck, eslint, `lint:copy`, vitest, generated API types up to date, build, bundle budget),
`ui-e2e` (Playwright with axe on the mock build; screenshots uploaded as artifact `ui-screenshots`),
`pages` (on `main` only: publishes the mock-data demo; owner enables Pages once: Settings -> Pages -> Source: GitHub Actions).
The existing stack job additionally proves, from U0 on: `GET /` returns the UI HTML, `GET /api/v1/apps` returns 200, and old routes still respond.
From U7: `scripts/ci_stack_check.py --mode core` and `--mode advanced` both pass.
Evidence for UI phases = green `ui` and `ui-e2e` jobs, the `ui-screenshots` artifact, and the Pages demo link.
```

### F. `.gitignore` - append
```
node_modules/
ui/dist/
ui/shots/
ui/playwright-report/
ui/test-results/
llmops_server/static/
```

### G. `docs/METRICS.md` - add under the first paragraph
```
The product UI does NOT read these metrics (it reads PostgreSQL rollups, see `docs/UI_ARCHITECTURE.md`). This endpoint feeds Grafana and external Prometheus users.
```

### H. `DECISIONS.md` - append to the log
```
- 2026-10-18 - product-ui - The product UI is a purpose-built React app served by llmops-server; Grafana becomes an optional advanced view - owner decision (Grafana alone is too intimidating for beginners).
- 2026-10-18 - product-ui - UI track is additive to the existing backend; compose profiles and any trace-page retirement are deferred to U7 - avoid breaking green CI.
- 2026-10-18 - product-ui - UI reads PostgreSQL rollups (backfilled) and a Postgres copy of logs, not Prometheus/Loki - keeps PromQL/LogQL out of the beginner path.
- 2026-10-18 - product-ui - Insights engine is rule-based and deterministic in v1 (no LLM) - explainable, testable, free.
- 2026-10-18 - product-ui - A mock build with fixture scenarios is published to GitHub Pages - owner reviews the UI without running anything.
```

### I. `PROGRESS.md` - add rows (keep every existing row and status)
```
| - | U-audit Adoption audit (no code) | in progress | docs/ui-review/adoption-audit.md |
| - | U0 UI foundations | todo | |
| - | U1 Setup and first run | todo | |
| - | U2 Overview | todo | |
| - | U3 Needs attention (insights engine) | todo | |
| - | U4 Requests and request story | todo | |
| - | U5 AI usage | todo | |
| - | U6 Quality and changes | todo | |
| - | U7 Polish and simplify the default stack | todo | |
```
Add a note: next phase is chosen by `docs/UI_PHASES.md` Section 1 (U-phases and any not-yet-built backend phases they require).
