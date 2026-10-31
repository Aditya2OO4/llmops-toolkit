# Guard audit (no code) - 2026-10-31

Spec audited: `docs/GUARD.md`. Nothing was built.

## a. Client identifier on request events?
**No.** `docs/EVENT_CONTRACT.md` (frozen v1) defines `span` attrs for `http_server` as `http.route`, `http.method`, `http.status`
only; the common fields are `type`, `service`, `env`. `llmops_toolkit/instrumentation/fastapi.py:60` sets exactly those three:
`sp.attrs.update({"http.route": route, "http.method": method, "http.status": status})`. No IP, user-agent or session is read.
Because "unknown fields are ignored" and `attrs` accepts up to 32 string/number/bool keys, the proposal below needs **no schema
change to `span`**: the SDK adds optional attrs. It is still a contract addition, so it needs owner approval and a version note.

**Proposed (owner approval needed):** on `http_server` spans, add optional attrs `client.id` (salted keyed hash of IP prefix +
user-agent, computed in the SDK, 12 hex chars) and `client.ua_family` (e.g. `browser`, `curl`, `ChatGPT-User`, `other`).
Salt = `LLMOPS_GUARD_SALT` (SDK env), default per-process random so nothing is linkable across restarts unless set.
Old SDKs omit the attrs; client rules stay silent for them.
Note: `http.route` is the route template, so GUARD-002 (sensitive route) matches templates, never raw paths.

## b. Where the evaluator lives, how to register
`llmops_server/insights/`: `evaluator.py` (thread), `rules/{requests,ai,quality,apps}.py` registered with `@rule("ID", requires=N)`
from `rules/__init__.py`, wording in `templates.py`, thresholds in `insights.yaml` (override with `LLMOPS_INSIGHTS_CONFIG`),
queries in `data.py`, store/upsert/snooze in `store.py`. Guard adds `rules/guard.py`, `GUARD-*` templates, a `guard.yaml`
(same loader pattern as `config.py`, env `LLMOPS_GUARD_CONFIG`) and a `data.py` query over per-client minute counts.
Per-client counts need a small new table (`client_minute`: app, env, minute, client, route_class, status_class, count),
filled by the writer, pruned by the existing retention thread (`GUARD_RAW_RETENTION_HOURS`). This is a migration
(`migrations/versions/000N_*.py`), not a contract change.

## c. LLM input/output storage
Prompt/response are **not** in the `llm` event. Only when `LLMOPS_CAPTURE_CONTENT=true` (default `false`,
`llmops_toolkit/config.py:18`) do they go into the matching span's `attrs` as `llm.prompt` / `llm.response`, each truncated to 4 KB,
raw (no masking). Consequence: GUARD-004/005 can only run when content capture is on. With it off they show
"Turn on content capture to check this" (P8). GUARD-005 must mask matches before storing the finding (first 4 chars + length).
Recommendation: put GUARD-004/005 in G0 but ship them `enabled: false` by default.

## d. UI extension points
Attention: `ui/src/screens/Attention.tsx` (+ `Attention.test.tsx`), strings in `ui/src/copy/en.ts`. Setup: `ui/src/screens/Setup.tsx`.
Mock scenarios: `ui/src/mocks/scenarios/*.ts` registered in `index.ts`, golden examples in `docs/ui-api-examples/`
(`npm run gen:examples`). A new `unusual-visitors.ts` fixture fits the existing pattern (copy `healthy.ts`, add GUARD findings).
Findings use the existing finding shape, so the UI API needs only an extra filter value for the chip, not a new endpoint
(plus "Ignore this client": one `POST` under `/api/v1`, a `UI_API.md` addition = frozen-contract change, owner approval).

## e. CI
`ci.yml` (unit matrix, stack core+advanced, cli, prod) runs pytest, so unit tests run in `unit`. Smallest stack addition:
`scripts/ci_guard.py` called from `ci_stack_check.py` (like `ci_ui6.py`): send normal demo traffic (expect 0 GUARD findings), then a
scripted burst (>= 100 requests in 5 min from one UA with a sensitive route hit), wait for the evaluator, assert one finding,
call ignore, assert it resolves. The evaluator interval is the only wait (assert within 2 min).

## f. Conflicts and risks
- `GUARD.md` s1a says per-request client id is a "contract gap"; EVENT_CONTRACT is FROZEN. Resolved by using optional attrs (a); needs approval.
- `GUARD.md` s6 "raw IP/UA kept 24 h": the SDK-hash design never sends raw IP/UA, so there is nothing raw to retain. Simpler and safer; stated as a deviation.
- `CLAUDE.md` precedence puts EVENT_CONTRACT above everything: G1 `interaction` event type is a real contract change (new `type`). Deferred to G1.
- AGENTS.md rule 3 / "no high-cardinality labels": client id must never become a Prometheus label. Postgres only.
- Risk to green CI: new migration, new writer path, one extra stack-check module (+ time). Mitigated by failing soft in the writer.
- Risk: sensitive-route default list (`/admin`, `/export`...) may match the demo app; check before enabling GUARD-002 in CI.

## Proposed G0 scope
SDK client hash attrs; migration + writer for `client_minute`; `guard.yaml`; GUARD-001..005 (004/005 disabled by default);
ignore-client; Attention chip; `unusual-visitors` fixture; unit tests per rule (fires / not / below minimum / ignored / humans-not-flagged);
`ci_guard.py`. Needs owner approval first: the `client.id` / `client.ua_family` attrs and the ignore-client API addition.
