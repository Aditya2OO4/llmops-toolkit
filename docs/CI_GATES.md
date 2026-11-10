# CI gates - what GitHub Actions must prove

The owner will not run anything locally. A green Actions run IS the acceptance
evidence. A red run blocks the next phase.

## Workflow layout (`.github/workflows/ci.yml`)
| Job | Runs on | What it does |
|---|---|---|
| `unit` | ubuntu-latest, Python 3.10 / 3.11 / 3.12 | install extras, `ruff check`, `ruff format --check`, `pytest -ra` (no Docker needed) |
| `stack` | ubuntu-latest | writes a CI `.env`, `docker compose up -d --wait`, runs `python scripts/ci_stack_check.py`, always dumps `docker compose logs` as an artifact on failure, `docker compose down -v` at the end |

`stack` needs `unit` to pass first. Later phases add steps to `stack`
(demo app, Celery worker, fake LLM server, eval runs); they never remove earlier ones.

## `scripts/ci_stack_check.py` requirements
- Pure Python (works on Windows too), `httpx` only, no bash.
- Reads base URLs and credentials from env vars, with local-dev defaults.
- Retries with a timeout (default 120 s total) instead of fixed sleeps.
- Prints a summary table at the end, for example:

```
CHECK                         RESULT
postgres healthy              OK
llmops-server /healthz        OK
prometheus target UP          OK
grafana datasource prometheus OK
grafana datasource loki       OK
grafana datasource postgres   OK
```
- Exits non-zero on the first failed check, after printing which one and why.
- Each phase adds its checks to this one script (grouped by phase) so the
  history of gates stays runnable.

## Rules
1. No real third-party API keys in CI. LLM calls go to a local fake
   OpenAI-compatible server (`examples/fake_llm/`) started inside compose.
2. Pin action versions and image tags. No `latest`.
3. CI secrets: none required for phases 0-13. Use `.env.ci` committed with throwaway values.
4. Flaky check? Fix the cause (wait for readiness properly). Do not add blind sleeps or retries that hide bugs.
5. If a gate cannot be automated, stop and ask the owner. Do not downgrade it to a manual check.

## How the agent reports evidence
Paste the final summary table and the Actions run name/URL. If the agent cannot
reach GitHub, say so and list the exact job names the owner should look at.

## UI gates (2026-10-18)
The UI track has its own workflow, `.github/workflows/ui.yml`, so the existing backend workflow is untouched. Jobs:
`detect` (gates on `ui/package.json`), `ui` (typecheck, eslint, `lint:copy`, vitest, generated API types up to date, build, bundle budget),
`ui-e2e` (Playwright with axe on the mock build; screenshots uploaded as artifact `ui-screenshots`),
`pages` (on `main` only: publishes the mock-data demo; owner enables Pages once: Settings -> Pages -> Source: GitHub Actions).
The existing stack job additionally proves, from U0 on: `GET /` returns the UI HTML, `GET /api/v1/apps` returns 200, and old routes still respond.
From U7: `scripts/ci_stack_check.py --mode core` and `--mode advanced` both pass.
Evidence for UI phases = green `ui` and `ui-e2e` jobs, the `ui-screenshots` artifact, and the Pages demo link.

## Guard gates (from G0)
Stack test: a scripted burst against the demo app produces a GUARD finding within 2 minutes; normal demo traffic produces none; "Ignore this client" suppresses it.
From G1: guard.js is < 5 KB, sends nothing when DNT/GPC is set, and the payload contains only the documented fields.
From G2: replay corpus report (plain, humanized, keyboard-only, assistive-tech simulations) with measured false-positive and miss rates printed in the job summary.
From G3: `scripts/ci_notify.py` (in the stack check): alerts are off by default; the test button reaches a capture webhook; normal traffic sends nothing; a scripted burst is held during quiet hours and then reaches the webhook exactly once, signed, about GUARD-001; unit tests (`tests/test_notify.py`) cover digest, quiet hours, once-per-finding, retries, scope, secrets never returned, and email with a stand-in SMTP server. Real email delivery is not tested in CI.