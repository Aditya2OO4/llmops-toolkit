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
