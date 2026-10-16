# PROGRESS

Current phase: 6 IN PROGRESS (see sub-steps below). Only the owner's "go" starts a phase.

| Phase | Status | CI evidence / notes |
|---|---|---|
| 0 Skeleton | done | CI green (unit 3.10/3.11/3.12); owner confirmed |
| 1 Stack in a box | done | CI green; owner confirmed |
| 2 Contract + ingest | done | CI green; owner confirmed |
| 3 SDK core | done | CI green on dad9f71 (e7ed8e3 red only for ruff format); owner confirmed |
| 4 FastAPI + logs + dashboards | done | CI green on 5299aaa; owner confirmed |
| 5 Celery + infra spans | done | CI green on 7ae94a5; owner confirmed (8 s queue poll accepted) |
| 6 LLM layer | in progress | see Phase 6 sub-steps |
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


## Phase 6 sub-steps (resume here if the session was interrupted)
- [x] pricing.py + data/prices.json; instrumentation/llm_usage.py (usage/text extractors, error classifier); instrumentation/llm.py (track_llm: sync/async/stream/async-stream)
- [x] unit tests (tests/test_llm.py 24, test_fake_llm.py 4; all passing locally)
- [x] examples/fake_llm (OpenAI-compatible: usage, SSE stream, 429, timeout, bad json) + compose service in `demo` profile
- [ ] demo app /llm endpoint; LLM dashboard (gen_dashboards.py -> llm.json, incl. Postgres TTFT panel)
- [ ] scripts/ci_phase6.py; run full stack check locally; docs; DECISIONS; push; wait for green CI
