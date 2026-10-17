# PROGRESS

Current phase: 12 built, awaiting CI + owner approval (owner said go 2026-10-17). Only the owner's "go" starts a phase.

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
| 12 Online eval | in progress | see sub-steps below |
| 13 Prove generality | todo | |
| 14 Prod story | todo | |
| 15 Polish | todo | |

Status values: todo / in progress / blocked / done (done = owner approved after green CI)

## Phase 12 sub-steps
- [x] llmops_toolkit/online.py (sampler, bounded queue, worker thread, no recursion, fork/exit safe)
- [x] track_llm hooks (sync, async, streams); settings LLMOPS_ONLINE_EVAL_EVALUATORS / _QUEUE_MAX
- [x] unit tests (off-path latency, trace linkage, no recursion, overflow)
- [x] scripts/ci_phase12.py (online scores tied to traces; interleaved latency test < 5 ms or < 3%)
- [x] docs, `llmops demo` enables online eval
- [x] local: full stack check green on an earlier phase-12 version (116 OK); phase-12 checks re-run 3x after the fixes (all OK). The final full local re-run was killed by low memory, so CI is the full check.
- [ ] CI green on the final phase-12 commit + owner approval

## Resume notes (checkpoint 2026-10-16, end of session)
- State: phases 0-8 done and green in CI (last phase commit 617cbae). Working tree clean, stack torn down.
- Next: Phase 9 - LLM-as-judge (faithfulness, relevance; rubric version + judge model + prompt hash stored),
  retrieval evaluators (recall_at_k, context_precision), `llmops eval compare`, non-zero exit on regression
  vs baseline; CI runs baseline then a degraded prompt (demo pipeline: prompt versions starting with "bad")
  and must see the gate FAIL. Judge calls go to the fake LLM (`fake/fake-judge` already in prices.json).
- Hooks already in place for Phase 9: eval results JSON in `.llmops/evals/<dataset>/<run_id>.json`
  (baseline source), `llmops_toolkit/eval/evaluators/registry.py` (`@evaluator`), `cli/eval_cmd.py`.
- How to resume: read CLAUDE.md, then this file and DECISIONS.md; set up `.venv` with
  `pip install -e ".[dev,cli,server,eval,celery]"`; run the stack with
  `docker compose --env-file .env -f docker/docker-compose.yml --profile demo up -d --build --wait`
  and `python scripts/ci_stack_check.py` (one module per phase in scripts/ci_phaseN.py).
- Local machine notes: `.env` is git-ignored (copy of .env.ci + `LLMOPS_POSTGRES_PORT=55432`, port 5432 is
  blocked); a local node process listens on [::]:3000, so scripts use 127.0.0.1; Docker Desktop rebuilds are
  slow (~4-6 min), run the stack check in the background.
- Process: checkpoint commits `phase-N: wip ...` during a phase; a green run on a wip commit is NOT the
  phase result - the final phase commit's run is. Run `ruff format --check` before every push.

