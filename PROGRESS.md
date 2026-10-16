# PROGRESS

Current phase: 7 IN PROGRESS (see sub-steps below). Only the owner's "go" starts a phase.

| Phase | Status | CI evidence / notes |
|---|---|---|
| 0 Skeleton | done | CI green (unit 3.10/3.11/3.12); owner confirmed |
| 1 Stack in a box | done | CI green; owner confirmed |
| 2 Contract + ingest | done | CI green; owner confirmed |
| 3 SDK core | done | CI green on dad9f71 (e7ed8e3 red only for ruff format); owner confirmed |
| 4 FastAPI + logs + dashboards | done | CI green on 5299aaa; owner confirmed |
| 5 Celery + infra spans | done | CI green on 7ae94a5; owner confirmed (8 s queue poll accepted) |
| 6 LLM layer | done | CI green on 3955528; owner confirmed |
| 7 Trace page | in progress | see Phase 7 sub-steps |
| 8 Eval core | todo | |
| 9 Judge + RAG evals + gate | todo | |
| 10 Eval -> dashboard | todo | |
| 11 CLI | todo | |
| 12 Online eval | todo | |
| 13 Prove generality | todo | |
| 14 Prod story | todo | |
| 15 Polish | todo | |

Status values: todo / in progress / blocked / done (done = owner approved after green CI)



## Phase 7 sub-steps (resume here if the session was interrupted)
- [x] llmops_server/ui.py (+ templates/trace.html): waterfall, Loki logs by trace_id, LLM calls; 400/404
- [x] unit tests tests/test_ui.py (tree, escaping, Loki down, 404/400)
- [ ] Grafana: Loki derived field -> trace page; Traces dashboard (slow traces + error spans, trace_id links); link on LLM recent calls
- [ ] scripts/ci_phase7.py; full local stack check; docs; DECISIONS; push; green CI
