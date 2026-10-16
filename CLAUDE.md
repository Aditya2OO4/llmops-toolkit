# CLAUDE.md - project memory for Claude Code

**Project:** `llmops-toolkit` - one-command monitoring + evaluation for
LLM-powered Python backends. Own Python SDK + FastAPI ingest server; data in
Prometheus (metrics), Loki (logs), PostgreSQL (traces / LLM calls / evals);
Grafana is the UI. **No OpenTelemetry.** Docs must say openly that it is built
on Prometheus, Loki, PostgreSQL and Grafana.

## Read order (before writing any code)
1. `ARCHITECTURE.md` - design, requirements, conventions (source of truth)
2. `docs/EVENT_CONTRACT.md` - exact wire format (FROZEN)
3. `docs/METRICS.md` - exact metric names and labels (FROZEN)
4. `docs/PHASES.md` - per-phase deliverables and automated acceptance checks
5. `docs/CI_GATES.md` - what CI must prove, and how
6. `AGENTS.md` - hard rules and known traps
7. `PROGRESS.md`, `DECISIONS.md` - current state and decision log

If two documents disagree, the precedence is: EVENT_CONTRACT / METRICS >
PHASES > ARCHITECTURE > everything else. Report the conflict; do not silently pick.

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
