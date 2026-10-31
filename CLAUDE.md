# CLAUDE.md - project memory for Claude Code

**Project:** `llmops-toolkit` - one-command monitoring + evaluation for
LLM-powered Python backends. Own Python SDK + FastAPI ingest server; data in
Prometheus (metrics), Loki (logs), PostgreSQL (traces / LLM calls / evals);
Grafana is the UI. **No OpenTelemetry.** Docs must say openly that it is built
on Prometheus, Loki, PostgreSQL and Grafana.

## Session start (keep it cheap - owner's request, 2026-10-21)
Read only `PROGRESS.md` (status table, "Resume here", file map, commands): it carries the next phase's spec
excerpts. Do NOT read the documents below in full at session start; open only the sections a task needs
(grep for the heading). Never read `DECISIONS.md` whole - grep it or read its last lines. Do not explore the
code tree; use the file map. Old phase notes are in `docs/progress-archive.md` (rarely needed).

## Reference documents (source of truth; read the relevant sections when a task needs them)
1. `ARCHITECTURE.md` - design, requirements, conventions (source of truth)
2. `docs/EVENT_CONTRACT.md` - exact wire format (FROZEN)
3. `docs/METRICS.md` - exact metric names and labels (FROZEN)
4. `docs/PHASES.md` - per-phase deliverables and automated acceptance checks
5. `docs/CI_GATES.md` - what CI must prove, and how
6. `AGENTS.md` - hard rules and known traps
7. `PROGRESS.md`, `DECISIONS.md` - current state and decision log
- `docs/PRODUCT_UX.md` - what the product UI is and why (principles P1-P10)
- `docs/GUARD.md` - notify-only unusual-behavior detection (phases G0-G3, built after the UI track)
- `docs/DESIGN_SYSTEM.md`, `docs/UI_ARCHITECTURE.md`, `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/UI_PHASES.md` - UI build details and phase order

If two documents disagree, the precedence is: EVENT_CONTRACT / METRICS >
PHASES > ARCHITECTURE > everything else. Report the conflict; do not silently pick.
`UI_API.md` is a frozen contract like `EVENT_CONTRACT.md`; `PRODUCT_UX.md` principles outrank visual preferences.

## Operating mode
- The owner does NOT run the stack locally. **GitHub Actions is the acceptance
  gate.** Every phase's "Done when" is an automated check that runs in CI and
  prints evidence in the Actions log. Never end a phase with "please run X and
  confirm".
- One phase at a time, in order. Only the word **"go"** from the owner starts a
  phase. Finish, report, stop.
- Start each phase in plan mode: state the plan, the files you will touch and
  the risks, then implement.
- If Docker is available in your sandbox, run the stack and show real output.
  If not, say so explicitly and rely on CI. Never claim something was verified
  that was not actually run.
- You cannot see a CI run unless you can reach GitHub. If you cannot, say so,
  and tell the owner exactly which workflow to open and what green looks like.

## Commands (valid once Phase 0 exists)
- Setup: `python -m venv .venv && pip install -e ".[dev,cli,server,eval]"`
- Lint: `ruff check . && ruff format --check .`
- Unit tests: `pytest -ra`
- Stack: `llmops up` / `llmops down` (wraps `docker compose -f docker/docker-compose.yml`)
- Stack check used by CI: `python scripts/ci_stack_check.py`

## Hard rules (short form; full list in AGENTS.md)
1. Frozen contracts: event schema, metric names/labels, public SDK API
   (`init`, `instrument_fastapi`, `instrument_celery`, `track_llm`, `span`).
   Change only via proposal + owner approval + version bump.
2. SDK never raises into or blocks the host app; bounded queue; drops on overflow.
3. No high-cardinality metric labels (no trace_id, user text, raw URL paths).
4. Config via env vars (pydantic-settings) only; no hardcoded keys or URLs.
5. No scope creep: ideas go to `DECISIONS.md` under "Ideas".
6. Never break earlier phases: unit tests and all earlier CI gates must pass.
7. Python 3.10+, type hints, ruff, modules < 300 lines, tests with every change.

## Git
One logical change per commit, message `phase-N: <what>`. Working tree clean at
the end of every phase. Update `PROGRESS.md` and `DECISIONS.md` in the same commit.

## End-of-phase report (always this format, then STOP)
1. Built (max 8 bullets)
2. Evidence (CI run name + log excerpt, or command + output)
3. Files changed
4. Decisions and deviations (with reasons)
5. Risks and known issues
6. Plan for the next phase and anything needed from the owner

## UI work
- The product is an answer-first UI for beginners, not a Grafana skin. Read `docs/PRODUCT_UX.md` before touching `ui/`.
- Skills in `.claude/skills/`: **llmops-ui-design** (use while building any UI) and **llmops-ui-review** (run before reporting a UI phase;
  it renders screenshots and you must look at them). Invoke them by name if they do not trigger on their own.
- The owner reviews UI through the GitHub Pages demo (mock data, all scenarios) and the `ui-screenshots` CI artifact.
- Order of work mixes backend and U-phases: follow `docs/UI_PHASES.md` Section 1. Existing working backend is not rewritten.
- UI commands (once `ui/` exists): `cd ui && npm ci && npm run dev:mock`;
  full check: `npm run typecheck && npm run lint && npm run lint:copy && npm test -- --run && npm run build && npm run e2e && npm run shots`.

## Guard work
- Guard NEVER blocks, slows or alters responses. Notify only. Wording is "unusual", not "bot"/"AI agent", unless the client declares itself.
- Behavior signals are timing numbers only; never collect keystrokes, form values, mouse trails or page content. Honor DNT/GPC.
- Rules must have tests proving assistive-tech, keyboard-only, autofill and own-team traffic do not fire them.
- Thresholds are heuristics in `guard.yaml`; if false-positive rates cannot be measured, ship rules disabled by default.
