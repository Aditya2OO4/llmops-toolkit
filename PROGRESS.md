# PROGRESS

Current phase: 2 (built, awaiting green CI + owner approval). Only the owner's "go" starts a phase.

| Phase | Status | CI evidence / notes |
|---|---|---|
| 0 Skeleton | done | CI green (unit 3.10/3.11/3.12); owner confirmed |
| 1 Stack in a box | done | CI green; owner confirmed |
| 2 Contract + ingest | in progress | local: 49 unit tests pass; ci_stack_check.py phase 2 all OK vs real Postgres+Loki; CI pending |
| 3 SDK core | todo | |
| 4 FastAPI + logs + dashboards | todo | |
| 5 Celery + infra spans | todo | |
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
