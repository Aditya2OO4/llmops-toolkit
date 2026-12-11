# PROGRESS

Current state (2026-12-05): everything is merged to `main` (0686176). Branch `release-finish` prepares the
first public release, version 0.1.0 (alpha); see "RELEASE-FINISH" under "Resume here". Nothing is published.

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
| 15 Polish | done | README + GIF + screenshots, `docs/why-not-otel.md`, LICENSE (MIT), CHANGELOG, wheel build + `twine check` + fresh-venv `llmops version` (`scripts/ci_wheel_check.py`, CI job `package`); the PyPI upload itself is not done (owner) |
| - | U-audit Adoption audit (no code) | done | docs/ui-review/adoption-audit.md; owner said go 2026-10-18 |
| - | U0 UI foundations | done | CI green on 8d120e1 (ci: unit, stack, cli, prod; ui: ui, ui-e2e, pages); owner approved 2026-10-20 |
| - | U1 Setup and first run | done | CI green on e8e907c (ui, ui-e2e, ui-live, pages); owner approved 2026-10-20 |
| - | U2 Overview | done | CI green on 2a35975 (ci + ui workflows); owner approved 2026-10-21 |
| - | U3 Needs attention (insights engine) | done | CI green on bf19a9d (ci + ui workflows); owner approved 2026-10-21 |
| - | U4 Requests and request story | done | CI green on afb490e (ci + ui workflows); owner approved 2026-10-21 |
| - | U5 AI usage | done | CI green on 3c56260 (ci + ui workflows); owner approved 2026-10-21 |
| - | U6 Quality and changes | done | CI green on de0e6b8 (ci + ui workflows); owner approved 2026-10-21 |
| - | U7 Polish and simplify the default stack | done | CI green on f3364de (ci + ui workflows); owner approved 2026-10-22 |
| - | G-audit Guard audit (no code) | done | docs/ui-review/guard-audit.md; awaiting owner "go G0" |
| - | G0 Guard server-side rules | done | CI green on 81c47e9; owner said go G1 2026-10-31; docs/ui-review/G0.md |
| - | G1 Guard browser beacon | done | CI green on 2a77a67; docs/ui-review/G1.md |
| - | G2 Guard combined signals + measurement | done | owner reported CI green 2026-11-10 (commit 6cb739a); docs/ui-review/G2.md |
| - | G3 Guard notifications | done | owner said go G3 2026-11-10; d006b27 red (kombu bug, not G3), fixed in 34128e4; 34128e4 `ui` red (guard-replay timeout), fixed in 8fe2653; owner reported checks green 2026-11-11; in main since, CI green on 4644288 (`ci` #82, `ui` #52); docs/ui-review/G3.md |
| - | V1 UI visual polish (not a numbered phase) | done | owner asked for it 2026-11-14 (two rounds); branch `ui-polish` merged into main; CI green on 4644288; see DECISIONS 2026-11-14 |

Next phase is chosen by `docs/UI_PHASES.md` Section 1 (U-phases and any not-yet-built backend phases they require).

## Release prep 0.1.0a1 (review-1 batches; branch `release-prep`; one commit per finding, `review-1 F-0NN: <what>`)
Every finding is first confirmed by code or a test (not real => no change, noted). Every fix gets a failing-then-passing test.

| Batch | Findings | Status |
|---|---|---|
| B0 Housekeeping (no code) | commit review + App Map docs, G3 row, D1-D6, this plan | done (574b1c4, b3712f7) |
| B1 Release blockers | F-008 (D2), F-001 (D1, wheel-install CI job `package`), F-028; Phase 15 additions (doctor without key, SDK default URL 127.0.0.1, warn once on empty key); docs/why-not-otel.md, CHANGELOG, twine check; README GIF = TODO for owner. **F-009 (license) deferred by the owner (2026-11-11), still a release blocker** | done (owner: CI green 2026-11-11) |
| B2 Security | F-006 (D4), F-010, F-003, F-016, F-004, F-005 | built, pushed; owner reported `ci` + `ui` green on 634748d (2026-11-12; 634748d = ui jobs survive an apt mirror outage, ubuntu-24.04 pin undone). Open: owner approval of contract wording (EVENT_CONTRACT interaction paragraph, UI_API beacon_key line) |
| B3 Data loss and correctness | F-002, F-007 (+ dropped-rows and queue-depth metrics from F-020), F-011, F-012, F-013 | built and pushed (d950551); owner reported `ci` + `ui` green 2026-11-12. CI check `scripts/ci_b3.py` (NUL batch, resend, PostgreSQL outage) is unproven locally (no Docker). Open: owner approval of the contract wording (X-LLMOps-Batch header, NUL removal, token/retries caps) |
| B4 The rest | F-014, F-015, F-017, F-021, F-022, F-023, F-025, F-026 | built and pushed (2f7c88c); owner reported `ci` + `ui` green 2026-11-12 (incl. Python 3.13/3.14 and the new `b4:` stack checks). 623 Python tests pass locally. Open: owner approval of F-023 default (kept on) and F-025 host check |
| Backlog (not in this run) | F-018, F-019, F-024, F-027, F-029: reason to be logged at B4 | - |

To confirm first (marked plausible/unverified in the review): F-002, F-004 (log content), F-005 part 3, F-018, F-022, F-024, F-025.
After B4: list what is still needed before a TestPyPI upload, then stop. Nothing is published in this run.

### Before a TestPyPI upload (written 2026-11-12, after B4 green; 2026-11-30: items 1 (LICENSE, MIT), 3 (merged) and 4 (README GIF) are done, the rest is the owner's)
Blocking:
1. **F-009 license**: owner gives the legal name (D3); add `LICENSE` (MIT), the `license` field + classifier, `authors`, and check the sdist includes it.
2. **Owner approval of the frozen-contract wording** (DECISIONS.md, the OPEN lines of B2 and B3): beacon key / per-prefix wording in EVENT_CONTRACT and UI_API;
   optional `X-LLMOps-Batch` header, NUL removal, token cap 10,000,000 and retries cap 1,000,000, "a 429 means nothing was stored".
3. **Merge `release-prep` into `main`**: the README images, CHANGELOG/Documentation/Demo links and the GitHub Pages demo all point at `main`.
4. **README GIF** (TODO in README.md line 22, owner records it) and a look at the README on the TestPyPI page (images show only once the repo is public).
5. **A TestPyPI account and API token** (or trusted publishing) and the upload itself, which is the owner's call: `python -m build`, `twine check`, `twine upload --repository testpypi dist/*`.
   Nothing in the repo publishes anything.
Then verify (needs the upload): in a clean venv `pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ "llmops-toolkit[server,cli]==0.1.0a1"`,
`llmops server`, send one event; CI job `package` already does this with the local wheel.
Owner decisions still open: F-023 default (accepting an incoming trace header stays on), F-025 (Host check: users with their own DNS name must set `LLMOPS_ALLOWED_HOSTS`),
F-014 salt warning (unconditional), F-029 (tracked internal files stay public or not).
B5 (2026-11-12, owner asked for the rest): F-018, F-019, F-024, F-027 fixed and F-029 checked (DECISIONS.md, B5 lines); pushed (c159159); owner reported `ci` + `ui` green 2026-11-12. 637 Python tests pass locally.
Known and not done: byte budget for the SERVER queues (the SDK buffer has one since 2026-11-26); two real server processes: closed 2026-12-09 by the `two-servers` CI job (R2b);
Python 3.14 was only ever run in CI. (Closed 2026-11-26, committed in ee60b8d: SDK byte budget and built-in redaction of captured content, see DECISIONS.)
After this: App Map (0.2.0 design in `docs/APP_MAP.md`) is the next track.

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## Resume here (read only this section, the status table above and the file map)
- **0.1.1 RELEASED 2026-12-11 - START HERE:** on PyPI with "Full provenance" (first Trusted Publishing run, release #4 on
  e106918, owner asked the agent to tag and approve). PR #5 (actions majors) merged after the upload. main = 0.1.2.dev0
  with an empty `## Unreleased`. PR #14 (UI dev-dep security fixes, Dependabot alerts 11 -> 0) and PR #15 (every action
  pinned to a SHA, test guards it) merged. Scorecard suggestions 71 -> 24: left are 12 CI `pip install` lines (need
  hash-locked requirement files), 4 Docker base images (digest pins + docker Dependabot entry) and checks a new solo
  project cannot pass yet (code review, fuzzing, CII badge, maintained < 90 days). `gh` now has the `workflow` scope.
- **PLAN (owner, 2026-12-11): next session builds items 1-6 below, shipped as the next version within a week.**
  Start with a plan-mode proposal: version 0.2.0 (login = new feature + UI_API change, owner approval first, so not
  0.1.2), order 1 Scorecard -> 5 major UI upgrades (alone, before login touches ui/) -> 2 login -> 3 load test ->
  6 ghcr image -> 4 examples (launch post AFTER the release is on PyPI). Login needs its design approved before code.
- **BACKLOG (owner, 2026-12-11) - not started, pick one per session on the owner's word:**
  1. Scorecard 5.7 -> ~6.5-7 (owner: "later"): SECURITY.md response times + disclosure timeline + private reporting
     link (Security-Policy 4 -> 10); release.yml attaches Sigstore signature files to the GitHub Release (Signed-Releases,
     counts from 0.1.2). Skip the rest (code review, branch protection, fuzzing, pip hash-locking).
  2. Login for the screens (biggest README known gap: today the server must stay on 127.0.0.1); needs a design + UI_API change.
  3. Load test at real volume and publish the numbers (README gap: "tested at small volumes").
  4. Adoption: examples for OpenAI / Anthropic / LangChain apps, then a launch post (r/Python, Show HN).
  5. Major UI dependency upgrades as one planned migration (React 19, TypeScript 7, Vite 8, ESLint 10; Dependabot now
     skips majors), every few months.
  6. Published server image on ghcr.io (D1 said none for the alpha).
  7. Housekeeping: delete merged branches (app-map, release-prep, release-finish, ui-polish, chore/*, feat/*, deps/*,
     ci/*); retire the server-rendered trace page (open since U7); the ideas list in DECISIONS.md "Ideas".
- **SECURITY SETTINGS 2026-12-11 - START HERE:** main is 0.1.1.dev0; Trusted Publishing ready (first run = next release, gives
  PyPI provenance; 0.1.0 has none and cannot get it). Repo settings turned on: private vulnerability reporting, dependency
  graph, Dependabot alerts + malware alerts + security updates, CodeQL default setup, secret scanning + push protection.
  Ruleset `protect-main` (block deletion + force push on main). CodeQL alert #1 (test TLS server without a minimum version)
  fixed in tests/test_r2_webhook_tls.py; secret alert #1 is the public Telegram docs example token in tests/test_b4_redact.py
  (fake, dismiss as "used in tests"). Dependabot: actions PR #5 (majors, CI green); npm PR #6 mixed React 19 / TS 7 / Vite 8
  majors and cannot install, so dependabot.yml now groups minor+patch only and ignores majors for pip and npm (migrations
  are done on purpose). 0.1.1 release commit prepared (owner asked 2026-12-11): version 0.1.1, CHANGELOG `## 0.1.1`
  (publishing/security only), README + quickstart status lines, OpenSSF Scorecard workflow (`scorecard.yml`) + badge.
  Next = the owner: push, CI green, tag `v0.1.1`, approve the `pypi` environment; then check "Provenance" on the
  PyPI files page and set main to 0.1.2.dev0 + `## Unreleased` (RELEASE.md step 6).
  Dependabot npm PRs ALWAYS fail `test_ui_static_stamp` (any ui/ change needs `python scripts/ui_static.py build`
  and a commit of BUILD_SOURCE_MANIFEST): fix them on a branch, never merge as-is. Branch `deps/ui-security-fixes`
  fixes all 11 dev-only UI alerts (vite 6.4.6, vitest 4.1.12, typescript-eslint 8.75.0, cross-spawn 7.1.2, ws;
  npm audit 0) and runs ci/ui once per Dependabot branch (no duplicate push run). PR #5 (actions) held until after 0.1.1.
- **RELEASED 2026-12-10 - START HERE:** 0.1.0 is on PyPI (https://pypi.org/project/llmops-toolkit/0.1.0/, uploaded by
  the owner from the GitHub Release `v0.1.0` on 5152973; same SHA-256 as the release job's files). Repo is public; PyPI page
  shows all images. TestPyPI dry run done first. Fresh-venv `pip install "llmops-toolkit[cli,server]"` + `llmops server`
  verified. README badges on main (69eb0eb; reach PyPI with the next version). Next per RELEASE.md: set the next version
  in pyproject.toml + empty CHANGELOG section, update tests/test_release_version.py (pins 0.1.0).
- **RELEASE-FINISH 2026-12-05 - START HERE:** branch `release-finish` off origin/main 0686176 (PRs #1-#3 merged: PeriodicJob
  cleanup and the soft light theme). Local only, NOT pushed, no upstream set. Owner's plan, one batch per "go R<n>": R1 privacy and
  repo hygiene (DONE, pushed); R2 IN PROGRESS 2026-12-09: R2a server byte budget (ff9795f) and R2b two-server CI job
  (`scripts/ci_two_servers.py`, 9/9 OK locally) committed, NOT pushed; R2c F-024 real TLS test (`tests/test_r2_webhook_tls.py`) committed; R2d 3.14 = CI only, two-servers job now also on 3.14; R2e docs synced, R2 DONE; R3 DONE (`docs/RELEASE.md`: runbook + decisions D1-D8, `--prerelease` dropped).
  Pushed 693354f; D1-D8 agreed 2026-12-09 and applied. NEXT = the owner: CI green, then follow RELEASE.md; R2 known gaps (server writer/Loki byte budget, CI check with two real server
  processes, F-024 against a real local HTTPS server, Python 3.14, cheap R1 fixes; then the backlog below, each gap closed or
  accepted with a reason); R3 release runbook (OPEN lines of DECISIONS.md with a recommendation each, `docs/RELEASE.md`).
  The agent never uploads, pushes, tags or changes visibility; the owner does.
  - **R1 commits:** version 0.1.0 everywhere + `tests/test_release_version.py` (fails on the old state); README status line with the
    known gaps and "How this was built". Build check: `llmops_toolkit-0.1.0.tar.gz` / `llmops_toolkit-0.1.0-py3-none-any.whl`,
    `twine check` PASSED, sdist = tracked files + setuptools metadata only (no `.env`).
  - **R1 findings for R2e (cheap fixes):** README images are relative (`docs/img/*`) and will not show on PyPI; `project.license` as a
    TOML table is deprecated (setuptools drops it 2027-02-18: use `license = "MIT"` + `license-files`, drop the license classifier);
    owner decisions pending on what tracked internal files to remove or ignore (R1 report, DECISIONS 2026-12-05).
  - **Not touched:** the 0.1.0a1 / 0.2.0a1 / 0.2.0.dev0 mentions in DECISIONS.md and older PROGRESS entries are history.
- **2026-11-25 (pushed, CI green on 4644288: `ci` #82, `ui` #52):** built UI is committed in `llmops_server/static` with `BUILD_SOURCE_MANIFEST` (per-file hashes of `ui/` source; `python scripts/ui_static.py build` refreshes it, CI and a unit test check it; builds are NOT byte-identical across machines, so never diff built files). Server warns when the UI build is missing and when `LLMOPS_API_KEY` is weak (that text must not contain `/v1/ingest`: `scripts/ci_prod_check.py` greps logs for it). react-router-dom is 7.18.7. Security audit + live attack run: `docs/ui-review/security-audit-2026-11-25.md`. All branches are merged into main. Owner still decides: F-029 (public author email), going public, tag `v0.2.0a1`, real-URL install test.
- **LAUNCH PREP 2026-11-24 (committed and pushed, CI green on 4644288):** version is now `0.2.0a1` (option (a) of the version decision; CHANGELOG merged into one
  entry). `.github/workflows/release.yml` builds UI + wheel on a `v*` tag and attaches it to a GitHub Release; README/quickstart install from that wheel
  URL (`pip install git+https` would ship NO UI: `llmops_server/static` is gitignored). New `docs/why-not-langfuse-phoenix.md` + README section. Verified
  locally: wheel built from a clean clone, `scripts/ci_wheel_check.py` 15/15 OK, `twine check` OK. NOT done (owner): make the repo public (`gh` not logged in),
  push tag `v0.2.0a1` AFTER merging, README GIF done 2026-11-24 (docs/img/demo.gif, recorded from the Pages demo) (LICENSE done: MIT, holder "Aditya", F-009 closed), real-app screenshot (item 4 skipped by owner), localhost default check (item 6 skipped).
- **UI VISUAL POLISH 2026-11-14 (merged into main, CI green on 4644288):** new shell, fonts, hero, motion, dark glow; details in DECISIONS 2026-11-14 and docs/DESIGN_SYSTEM.md. The Pages demo is redeployed from main on every push.
- **CHECKPOINT 2026-11-12 (end of session) - START HERE NEXT SESSION:**
  - **Git:** `main` = `origin/main` = `app-map` = 52a3e01 (A6) at the time of writing; the checkpoint commit may sit on top, local only
    (ask before pushing). Branch `release-prep` is merged and can be deleted. Pushing to `main` runs the `pages` job (demo with mock
    data at https://aditya2oo4.github.io/llmops-toolkit/): ask the owner whether the App map shows there (a direct link to a deep path may 404 on Pages).
  - **Built and green:** release prep B0-B5 (every review finding F-001..F-029 fixed or answered except F-009), App map A0-A6 (A7 skipped,
    D6). 749 Python tests, 143+ UI unit tests, mock e2e, live e2e (`ui/e2e-live/map.spec.ts` passes on a real server) and the PostgreSQL
    stack checks (`scripts/ci_b3.py`, `scripts/ci_map.py`) were reported green by the owner. Review: `docs/ui-review/A.md`.
  - **DECISION NEEDED (version and release order):** `main` now has version `0.2.0.dev0` and the App map, but the plan (D6) was to upload
    `0.1.0a1` first and ship the map as `0.2.0`. Options: (a) upload the alpha WITH the map as `0.2.0a1` (change `pyproject.toml`,
    CHANGELOG heading, README/quickstart "0.1.0a1" mentions); (b) reset `main`'s version to `0.1.0a1` and keep the map behind a branch.
  - **Blocking the TestPyPI upload:** F-009 license (owner gives the legal name: MIT `LICENSE`, `license` field + classifier, `authors`,
    sdist check); the owner's TestPyPI account and token (nothing in the repo publishes); README GIF (TODO at README.md line 22).
  - **Owner approvals still open (DECISIONS.md, OPEN lines):** frozen-contract wording from B2 (beacon key, per-prefix limits) and B3
    (`X-LLMOps-Batch`, NUL removal, token/retries caps, "429 means nothing stored"); F-023 trace-header default (kept ON); F-025 Host check
    (people using their own DNS name must set `LLMOPS_ALLOWED_HOSTS`); F-014 salt warning (unconditional); F-029
    (the commit author email becomes public; tracked internal files stay public or not); mark G3 and Phase 15 rows done.
  - **Not proven / known gaps:** (F-024 real TLS and two real server processes closed 2026-12-09, R2b/R2c);
    Python 3.14 CI only (unit + two-servers, accepted R2d); byte budgets for the SDK buffer (2026-11-26) and the server queues (R2a, 2026-12-09) are built;
    A7 (explain this step) and renaming steps in the UI not built by decision.
  - **Next session menu:** (1) answer the version decision and give the legal name, then I do the license + version + changelog; (2) check the
    Pages demo; (3) TestPyPI upload and clean-venv install; (4) mark G3/Phase 15 done and tidy PROGRESS; (5) whatever the owner wants next.
  - **Local machine (Windows, no Docker run this session):** `.venv` works; ui deps installed; Playwright Chromium works. A local demo
    server may still be running (`npm run dev:mock -- --port 5174`; stops with the session). Heredocs through the Bash tool mangle backslashes
    and quotes: write files with the Write/Edit tools. Python `write_text` on Windows writes CRLF: use `write_bytes` for files that must stay LF
    (e.g. `llmops_server/guard/guard.js`, 5 KB limit counted in LF bytes). Model advice given to the owner: Opus for the hard backend parts.
- **APP MAP TRACK (branch `app-map`, off release-prep; release-prep is merged into main):** A0 and A1 done (owner: CI green). **A2-A6 BUILT 2026-11-12 in one go (8da6293 and earlier); later pushed, merged into main, CI green (see the CHECKPOINT above). Original note:** ask the owner to push `app-map`, then report `ci` (unit 3.10-3.14; stack core/advanced: `map A1`, `map A2`, `map A3` checks incl. the p95 gate and truncate-and-rebuild on PostgreSQL) and `ui` (unit, mock e2e incl. `map.spec.ts`, shots, ui-live `map.spec.ts`). Review: `docs/ui-review/A.md`. Next: fix what CI finds, then the owner decides when the map ships (0.2.0, after the 0.1.0a1 upload; version on this branch is `0.2.0.dev0`). A7 skipped (D6).
  A0 files: `llmops_server/api_ui/models_map.py`, `api_ui/map.py` (empty), `ui/src/mocks/scenarios/maps.ts`, `docs/ui-api-examples/*.json` (`maps`), `tests/test_ui_map_contract.py`. A2 migration is `0008` (see DECISIONS). Brief: `docs/APP_MAP.md` (read sections 6 and 2-3 for the sub-step you build). Model advice given to the owner: Opus for A2, A3, A5; Sonnet is fine for A0, A1, A4, A6.
- **RELEASE PREP FINISHED 2026-11-12 (CI green on c159159; every finding F-001..F-029 is fixed or answered except F-009, the license).** Next: owner gives the legal name -> LICENSE, then the owner's own steps.
- **B4 DONE 2026-11-12 (CI green):** release prep batches B0-B4 are finished; read the section "Before a TestPyPI upload" above. Next needs the owner (legal name, contract approvals, GIF, merge). Old note:  F-026, F-014, F-022, F-021, F-023, F-015, F-017, F-025 committed on `release-prep` (not pushed). Ask the owner to push and report `ci` and `ui` (ui: Setup step 4 has a new proxy note). Then: list what is still needed before a TestPyPI upload and STOP (nothing is published in this run). Backlog reasons are in DECISIONS.md (last line).
- **B3 (done, CI green 2026-11-12):** commits F-013, F-012, F-011 and one for F-002 + F-007 + F-020 on `release-prep`, not pushed. Ask the owner to push and report `ci` (new step `b3:` checks in stack core/advanced; migration 0007 on PostgreSQL) and `ui`. Then the owner approves the B2 and B3 contract wording (DECISIONS.md, last two OPEN lines). Next is B4 on "go B4".
  - B3 local proof: new tests `tests/test_b3_*.py` (sdk_config, backfill, dedupe, writer) fail before the fix and pass after; ruff clean. Not run locally: Docker stack, PostgreSQL (NUL / outage), so F-002 on PostgreSQL is first proven by CI.
  - Files: `llmops_server/worker.py` (outage retry, drop metrics), `db.py` (is_outage, row-by-row give_up), `batch_ids.py`, `ingest.py` (X-LLMOps-Batch), `schemas.py` (strip_nul, caps), `backfill.py` (covered_since), migration `0007_llm_calls_unique.py`, SDK `config.py` / `__init__.py` / `transport.py`.
- **UPDATE 2026-11-12:** owner reported `ci` and `ui` green on 634748d (HEAD, B2 + CI apt-mirror fix). B2 CI is confirmed. Still open:
  owner approval of the frozen-contract wording. Next is B3 on "go B3".
- **CHECKPOINT 2026-11-11 (release prep):** branch `release-prep`, B0 + B1 (CI green) + B2 pushed. (CI result for B2 now confirmed, see
  update above.) It asked for the CI result of the B2 push: `ci` (unit, package, stack core/advanced with ci_guard, cli, prod with 5 new
  checks: guard.js + beacon through Caddy, visitor id not Caddy's, salt in container, no ingest access log lines) and `ui`
  (Setup copy for a held-back key). Then ask the owner to approve the frozen-contract wording (B2 report). Next is B3 on "go B3".
  F-009 (MIT LICENSE) is deferred by the owner and still blocks the upload (D3 needs the legal name). App Map after B4, next session.
  - B2 local proof: every targeted pytest file for the B2 changes passed (the local full-suite run was stopped by Claude Code for
    low memory, not failed; CI runs the full suite), ruff clean, UI typecheck/lint/lint:copy/107 vitest/build OK, both compose files pass
    `docker compose config` (no Docker engine started). Not run locally: the stack and prod checks (Docker).
  - Local proof for B1: 496 Python tests pass (11 new); `python -m build` + `twine check` PASSED; `scripts/ci_wheel_check.py` 15/15 OK
    on SQLite in a clean venv outside the repo (PostgreSQL variant only runs in CI: no local Docker). The G3 notes below are history.
- **CHECKPOINT 2026-11-10 (Guard track):** first ask the owner for the CI result of **34128e4** (`ci` and `ui` workflows).
  - G2 done (owner: CI green). G3 (notifications) is committed and pushed: d006b27 (feature) + 34128e4 (fix). Alerts per app/env (webhook +
    email), digest for `fyi`, quiet hours, Alerts screen at `/apps/:app/alerts` (link on Needs attention, shortcut `g n`).
  - CI on d006b27: `ui` green; `stack (core)`, `stack (advanced)`, `cli` red. Cause was NOT G3: kombu 5.7.0 imports `packaging` in its Redis
    transport without declaring it, so the Celery demo worker crashed at start (`prod` has no worker, so it passed). 34128e4 adds
    `packaging>=23.0` to the `celery` extra. Verified locally on real Docker: stack healthy, all 6 `ci_notify.py` checks OK.
  - 2026-11-11: on 34128e4 `ci` went green, but `ui` / `guard-replay` went red: the single corpus test (480 sessions) hit its
    600 s Playwright timeout (step failed at 10m 3s; on d006b27 it only just fit). Fixed by making it one test per profile and
    raising the job timeout to 45 min. No Guard logic changed. Check that the next `ui` run is green.
  - If 34128e4 is still red: ask for the failed step + log tail (the job uploads `stack-logs-*` / `cli-stack-logs` artifacts on failure).
    Least-proven piece in CI: the server container reaching the capture webhook via `extra_hosts: host.docker.internal:host-gateway` (Linux).
  - If green and owner approves: mark G3 done, the Guard track is finished; next is Phase 15 Polish (needs "go").
  - Local proof: 485 Python tests pass, 22 new; 105 UI tests, 4 new; axe + zoom on Alerts pass in real Chromium. Real email only proven with a stand-in SMTP server.
  - Local machine: Postgres port moved to 25432 in `.env` (55432 got reserved by Windows). Docker stack is stopped (volumes kept).
    Untracked `docs/ui-review/FABLE-REVIEW-1.md` appeared that this session did not create; it was left uncommitted, ask the owner about it.
- **Old checkpoint (2026-10-31):** G0 (CI green 81c47e9), G1 (CI green 2a77a67); G2 measured 0/300 simulated people flagged, plain scripts
  noticed 100% (`docs/ui-review/G2.md`). `ui/shots` holds only a few new screenshots (old ones were deleted on request).
- **Open owner decisions (DECISIONS.md, 2026-10-31):** (1) guard.js uses a public beacon key in `/v1/ingest?key=` (text/plain), accepted only
  for `interaction` events; (2) the server briefly sees the visitor's IP on a beacon request, hashes it at once, never stores it;
  (3) GUARD-006..009 ship OFF (`LLMOPS_GUARD_BROWSER_RULES=true` turns them on): switch the default on or not.
- **Not built / ideas:** Attention note "Turn on click tracking to check this"; per-visitor filter on Requests (finding links carry `client`
  but Requests ignores it); client ids change on SDK restart unless `LLMOPS_GUARD_SALT` is set; Docker/Postgres path of Guard only proven by CI.
- **Old state (2026-10-22):** U7 done (CI green on f3364de, owner approved). All U-phases done. Open question for the owner: retire the old
  trace page `/ui/traces/{id}` (Phase 7)? Not retired.
- **Next:** whichever the owner says "go" to: G3, or backend Phase 15 Polish (the last backend phase).
- **Phase 15 brief (docs/PHASES.md):** README with GIF and screenshots (README + docs/img/*.png exist since U7; a GIF is
  still missing), `docs/why-not-otel.md`, PyPI packaging, license, changelog. Acceptance (CI): `python -m build` succeeds,
  `twine check` passes, a fresh venv install runs `llmops version`. Amendment: the published Docker image includes the UI
  build. Proposed by U7 (owner to decide): a Lighthouse job on the real build (measured by hand: 94-96 perf, 100 a11y).
- **Phase 15 additions (owner approved 2026-10-22, found connecting the owner's own app):** (1) `llmops doctor` with no
  key prints `LocalProtocolError` (empty `Bearer ` header, `llmops_cli/doctor.py`); say "LLMOPS_API_KEY not set" and skip the
  check. (2) SDK default URL `http://localhost:8765` (`llmops_toolkit/config.py`) fails on Windows (IPv6 first); use
  127.0.0.1. (3) SDK warns only "could not deliver"; at `init()` warn once that LLMOPS_API_KEY is empty (never raise).
  Also worth one line in quickstart: `$env:` vars apply to the current terminal only.
- **Stack modes:** default = postgres + server; `--profile advanced` (`llmops up --advanced`) adds Prometheus, Loki, Grafana;
  `scripts/ci_stack_check.py --mode core|advanced` (CI runs both). Advanced runs every backend check (about 15 min locally).
- **How to work cheaply:** do not read ARCHITECTURE / PRODUCT_UX / DESIGN_SYSTEM / UI_ARCHITECTURE in full; grep the section you need.
  Never read DECISIONS.md whole: `grep -n "U7" DECISIONS.md` or read its last 30 lines. Use the file map instead of exploring.
  Run targeted tests locally; CI runs the full browser suite. Ask the owner to start Docker Desktop when a stack check is needed.
  Do not run Lighthouse / big test runs while the Docker stack check runs: this machine is short of memory (Postgres crashed once).
  The ui/ code has no Prettier config: files are hand-formatted at about 120 columns (do not run default Prettier).

## U7 sub-steps
- [x] compose profiles (core / advanced / demo), Loki push pauses without Loki, CLI `--advanced`, doctor SKIP
- [x] `GET /api/v1/advanced` + Advanced screen + fixtures; shortcuts g o/a/r/i/q; range switch hidden on Quality
- [x] stack check `--mode core|advanced` (+ ci_ui7), ci.yml matrix; core mode all 31 OK locally
- [x] writer bug: duplicate span in one batch double-counted in rollups (fixed + test)
- [x] e2e: axe every screen x scenario x theme, 200% text/zoom every screen, reduced motion; shots + Advanced + 320 px
- [x] route-level code splitting; layout-shift fix; README + quickstart
- [x] advanced mode: all 142 checks OK locally on fresh volumes (an earlier run hit a Postgres crash under local memory pressure)
- [x] Lighthouse: real build 94-96 perf / 100 a11y after gzip; mock build 67-71 (fake data generated in the browser); review docs/ui-review/U7.md
- [x] commit + push
- [x] CI green on f3364de + owner approval; old trace page decision still open (not retired)

## File map (read this instead of exploring; update it when files move)
- Guard (G3): `llmops_server/notify/` (`store.py` settings + send log, `job.py` NotifyJob/run_once/plan, `channels.py` webhook + SMTP, `render.py` wording), API `api_ui/alerts.py`,
  tables `alert_settings` + `notifications` (migration 0006), env `LLMOPS_SMTP_*`, `LLMOPS_PUBLIC_URL`, `LLMOPS_NOTIFY_*`, UI `ui/src/screens/Alerts.tsx`, tests `tests/test_notify.py`, `ui/src/screens/Alerts.test.tsx`, CI `scripts/ci_notify.py`.
- Guard (G2): rule GUARD-009 in `insights/rules/guard_browser.py`; replay corpus `ui/e2e-guard/corpus.spec.ts` (`npm run e2e:guard`, real Chromium, 16 profiles), report `scripts/guard_replay_report.py` -> `docs/ui-review/G2.md`; CI job `guard-replay` in `ui.yml`.
- Guard (G1): `llmops_server/guard/guard.js` (served at `/guard.js`), `beacon.py` (beacon key, visitor id, limiter), `InteractionEvent` in `schemas.py`, table `interactions` (migration 0005), rules `insights/rules/guard_browser.py` (GUARD-006..008, off by default), UI Setup step 4, tests `tests/test_guard_browser.py`, `ui/src/guard/guard.test.ts`.
- Guard (G0): `llmops_server/guard/` (`guard.yaml`, `agents.yaml`, `config.py`, `data.py`, `patterns.py`, `store.py` ignore list), rules `insights/rules/guard.py`,
  API `api_ui/guard.py`, tables `client_rollups` + `guard_ignores` (migration 0004), SDK `llmops_toolkit/instrumentation/client_id.py`,
  UI `Attention.tsx` chip + `InsightItem` ignore buttons + scenario `unusual-visitors`, CI `scripts/ci_guard.py`, tests `tests/test_guard*.py`.
- CLI: `llmops_cli/` (was `cli/`, F-008): `entry.py` (console script, typer hint), `main.py`, `server_cmd.py` (`llmops server`, pip-only), `stack.py`, `doctor.py`, `demo.py`, `init_cmd.py`, `eval_cmd.py`.
  Server entry `llmops_server/serve.py` (bind check, uvicorn without access log; Docker CMD), `local_only.py` (D4 loopback gate),
  `beacon.py` (beacon key setting, Limiter per IP prefix, Budget, page check, KnownApps). Tests `tests/test_beacon_{key,limits,fakes}.py`,
  `tests/test_local_only.py`, `tests/test_stack_config.py`.
  Packaging: UI copied to `llmops_server/static` (git-ignored) by CI job `package`; `scripts/ci_wheel_check.py` (clean venv, README run); tests `tests/test_packaging.py`, `tests/test_cli_pip.py`, `tests/test_phase15.py`.
- Server: `llmops_server/` - `main.py` (startup: migrate, backfill, retention + insights threads), `config.py` (LLMOPS_* settings),
  `db.py` (writer), `rollups.py` + `models_ui.py` (rollup/logs/insights tables), `migrations/versions/000N_*.py`.
- UI read API: `llmops_server/api_ui/` - `router.py` (endpoints), `models.py` + `models_requests.py` + `models_ai.py` + `models_quality.py` (frozen Pydantic shapes), `advanced.py` (Advanced health, own router), `summary.py` (Overview, `changes()`), `requests.py` (Requests + story), `ai.py` (AI usage + series), `quality.py` (Quality versions + compare), `queries.py`; `llmops_server/trace_data.py` (one trace, shared with /ui/traces).
- Insights engine: `llmops_server/insights/` - `insights.yaml` (thresholds), `rules/{requests,ai,quality,apps}.py`, `templates.py` (wording),
  `store.py` (upsert/resolve/snooze), `evaluator.py` (thread).
- Contracts: `docs/UI_API.md`, `docs/INSIGHTS.md`, `docs/EVENT_CONTRACT.md`; OpenAPI `docs/ui-api/openapi.json` (`python scripts/export_ui_openapi.py`, then `cd ui && npm run gen:api`).
- UI: `ui/src/` - `routes.tsx`, `screens/` (Overview, Attention, Requests, RequestStory, AiUsage, Quality, Setup, Advanced; all but Overview lazy in routes.tsx), `lib/shortcuts.ts`, `components/`, `copy/en.ts` (all strings), `api/` (client, mockClient, hooks),
  `mocks/scenarios/*.ts` (fixtures = golden examples in `docs/ui-api-examples/`, `npm run gen:examples`).
- Tests: `tests/test_ui_*.py`, `tests/test_insights_*.py` (+ `insights_helpers.py`); UI `ui/src/**/*.test.tsx`, `ui/e2e/*.spec.ts`, live `ui/e2e-live/*.spec.ts`.
- Stack checks: `scripts/ci_stack_check.py` -> `ci_phaseN.py`, `ci_ui0/2/3/4/5/6/7.py` (ci_ui6 uses `evals/ci/quality_u6.yaml`; ci_ui7 seeds core mode), `--mode core|advanced`; CI in `.github/workflows/ci.yml`, `ui.yml`.
- Reviews: `docs/ui-review/U*.md`; decisions `DECISIONS.md` (newest at the end of the log section).

## Commands and local quirks
- Python: `.venv/Scripts/python -m pytest -q tests/<file>`; `.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .` before every push.
- UI (`cd ui`): `npm run typecheck && npm run lint && npm run lint:copy && npx vitest --run`; one spec: `npx playwright test e2e/<x>.spec.ts` (after `npm run build`);
  shots: `npx playwright test --grep @shots -g "shot <name>"` then look at `ui/shots/*.png`; goldens: `npm run gen:examples`; API types: `python scripts/export_ui_openapi.py && npm run gen:api`;
  live: `LLMOPS_PYTHON="<abs path>\.venv\Scripts\python.exe" npm run e2e:live`.
- Stack: `docker compose --env-file .env -f docker/docker-compose.yml [--profile advanced] --profile demo up -d --build --wait` (core 4-6 min; run in background), then one module:
  `.venv/Scripts/python -c "import sys; sys.path.insert(0,'scripts'); import ci_ui6, ci_lib; ci_ui6.run(); ci_lib.summary()"`, or all: `python scripts/ci_stack_check.py --mode core`; stop with `... --profile advanced --profile demo down -v`.
- `.env` is git-ignored (copy of .env.ci + LLMOPS_POSTGRES_PORT=55432 because 5432 is blocked, Grafana on 3300). Use 127.0.0.1, not localhost (a node process owns :3000).
- Bash heredocs with quotes can break in this shell: write files with the Write tool. `gh` is not installed: the owner reports CI results.
- Commits `phase-U<n>: ...`, report in the CLAUDE.md format, then stop.
