# Guard track adoption - instructions for the agent working in the EXISTING repo

The UI track (U-phases) is done. This package adds ONE spec, `docs/GUARD.md`: notify-only detection of unusual visitor
behavior (including click speed and navigation speed). It is additive. Do not break anything green.

## Owner: paste this into Claude Code
```
I attached guard-track.zip. Unzip into the repo root WITHOUT overwriting existing files (if a path exists, stop and tell me).
Read GUARD_ADOPTION.md and follow it exactly. Do not write application code yet.
Phase 1 is the audit (docs/ui-review/guard-audit.md) plus the doc edits it lists. Then stop and wait for "go".
I will not run anything locally; GitHub Actions and the Pages demo are my acceptance gate.
```

## Steps
1. Read: `docs/GUARD.md`, then `docs/INSIGHTS.md`, `docs/EVENT_CONTRACT.md`, `docs/UI_API.md`, `docs/PRODUCT_UX.md` (Section 8 glossary), `AGENTS.md`.
2. Audit (no code) -> `docs/ui-review/guard-audit.md`:
   a. Do request/span events already carry any client identifier (IP, user-agent, session)? Quote the contract and the SDK code (file paths).
   b. Where does the insights evaluator live, and how do I register new rules, templates and `guard.yaml` settings the same way?
   c. Where are LLM input/output stored (needed for GUARD-004/005) and are they stored at all, masked or raw? Quote privacy settings.
   d. How does the UI Setup screen and Attention screen get extended (file paths), and do the mock scenarios support a new `unusual-visitors` fixture?
   e. Which CI jobs would run Guard tests; what is the smallest addition to the existing stack check that proves "scripted burst -> finding, normal traffic -> none"?
   f. Conflicts between GUARD.md and existing code or docs (quote both sides). Risks to green CI. Proposed G0 scope and the exact contract change, if any.
3. Apply the edits below (append only, preserve existing content).
4. Report in the standard end-of-phase format from `CLAUDE.md`, then STOP and wait for "go". Only "go G0" starts G0.

## Exact edits
### A. `CLAUDE.md` - add to read order and append
Read order: `- docs/GUARD.md - notify-only unusual-behavior detection (phases G0-G3, built after the UI track)`
Append:
```
## Guard work
- Guard NEVER blocks, slows or alters responses. Notify only. Wording is "unusual", not "bot"/"AI agent", unless the client declares itself.
- Behavior signals are timing numbers only; never collect keystrokes, form values, mouse trails or page content. Honor DNT/GPC.
- Rules must have tests proving assistive-tech, keyboard-only, autofill and own-team traffic do not fire them.
- Thresholds are heuristics in `guard.yaml`; if false-positive rates cannot be measured, ship rules disabled by default.
```
### B. `AGENTS.md` - append
```
17. Guard: never add blocking, rate limiting or challenge behavior. Raw IPs never leave the host app (SDK hashes); contract changes need owner approval + version bump.
```
### C. `docs/PHASES.md` or `docs/UI_PHASES.md` - append
`## After U7 (owner decides when): G0 server-side rules, G1 browser timing beacon (new "interaction" event type), G2 combined signals + measured false-positive report, G3 notifications. Spec: docs/GUARD.md. Each needs its own "go".`
### D. `docs/CI_GATES.md` - append
```
## Guard gates (from G0)
Stack test: a scripted burst against the demo app produces a GUARD finding within 2 minutes; normal demo traffic produces none; "Ignore this client" suppresses it.
From G1: guard.js is < 5 KB, sends nothing when DNT/GPC is set, and the payload contains only the documented fields.
From G2: replay corpus report (plain, humanized, keyboard-only, assistive-tech simulations) with measured false-positive and miss rates printed in the job summary.
```
### E. `PROGRESS.md` rows: `G-audit` (in progress), `G0`, `G1`, `G2`, `G3` (todo).
### F. `DECISIONS.md`
```
- 2026-10-31 - guard - Notify-only; "unusual" wording; click/navigation speed via optional <5 KB timing-only browser script; spec in docs/GUARD.md; built after U7 - owner decision.
- 2026-10-31 - guard - Any new event type or per-request client field needs a contract version bump and owner approval before it is built.
```
