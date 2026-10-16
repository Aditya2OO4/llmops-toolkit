# PROGRESS

Current phase: 5 IN PROGRESS (see sub-steps below). Only the owner's "go" starts a phase.

| Phase | Status | CI evidence / notes |
|---|---|---|
| 0 Skeleton | done | CI green (unit 3.10/3.11/3.12); owner confirmed |
| 1 Stack in a box | done | CI green; owner confirmed |
| 2 Contract + ingest | done | CI green; owner confirmed |
| 3 SDK core | done | CI green on dad9f71 (e7ed8e3 red only for ruff format); owner confirmed |
| 4 FastAPI + logs + dashboards | done | CI green on 5299aaa; owner confirmed |
| 5 Celery + infra spans | in progress | see Phase 5 sub-steps |
| 6 LLM layer | todo | |
| 7 Trace page | todo | |
| 8 Eval core | todo | |
| 9 Judge + RAG evals + gate | todo | |
| 10 Eval -> dashboard | todo | |
| 11 CLI | todo | |
| 12 Online eval | todo | |
| 13 Prove generality | todo | |
| 14 Prod story | todo | |
| 15 Polish | todo | |

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## Phase 5 sub-steps (resume here if the session was interrupted)
- [x] SDK: fork-safe runtime, LeafSpan, instrument_celery (publish span + header + task span/events), Redis queue poller, httpx + SQLAlchemy leaf spans, auto-instrument thread
- [x] Unit tests (99 passing locally: tests/test_infra.py incl. real in-process Celery worker)
- [x] compose `demo` profile (redis + demo-worker), docker/demo/Dockerfile, ci.yml uses --profile demo, `llmops up --demo`
- [ ] scripts/ci_phase5.py (+ entry in ci_stack_check.py): run demo API + worker, assert one trace http->publish->task->db, celery metrics
- [ ] run `llmops up --demo` + `python scripts/ci_stack_check.py` locally; fix issues
- [ ] dashboard: extra Celery panel; docs/quickstart.md; DECISIONS.md; push; wait for green CI; owner approval
Local note: .env is git-ignored; mine sets LLMOPS_POSTGRES_PORT=55432 (5432 blocked). Redis host port: LLMOPS_REDIS_PORT (default 6379).
