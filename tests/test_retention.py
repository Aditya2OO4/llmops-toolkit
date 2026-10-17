"""Phase 14: the retention job deletes expired rows only."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from llmops_server import retention
from llmops_server.db import make_engine, migrate
from llmops_server.models import EvalRun, EvalScore, LlmCall, Span, Task

NOW = datetime(2026, 10, 17, tzinfo=timezone.utc)


def _db(tmp_path):
    url = f"sqlite:///{tmp_path / 'r.db'}"
    migrate(url)
    return make_engine(url)


def _seed(engine, age_days: float, run: str, n: int) -> None:
    ts = NOW - timedelta(days=age_days)
    base = {"service": "s", "env": "e"}
    with engine.begin() as conn:
        conn.execute(
            EvalRun.__table__.insert(),
            [{**base, "run_id": run, "prompt_version": "v", "git_sha": None, "mode": "offline",
              "started_at": ts}],
        )  # fmt: skip
        for i in range(n):
            tid = f"{run}{i}".ljust(32, "0")[:32]
            conn.execute(
                Span.__table__.insert(),
                {**base, "trace_id": tid, "span_id": "a" * 16, "parent_id": None, "name": "x",
                 "kind": "internal", "start_ts": ts, "duration_ms": 1.0, "status": "ok",
                 "attrs": {}},
            )  # fmt: skip
            conn.execute(
                LlmCall.__table__.insert(),
                {**base, "trace_id": tid, "span_id": "b" * 16, "provider": "p", "model": "m",
                 "prompt_version": None, "input_tokens": 1, "output_tokens": 1, "cost_usd": 0.0,
                 "latency_ms": 1.0, "ttft_ms": None, "streaming": False, "error": None, "ts": ts},
            )  # fmt: skip
            conn.execute(
                Task.__table__.insert(),
                {**base, "task": "t", "queue": "q", "state": "success", "duration_ms": 1.0,
                 "retries": 0, "trace_id": tid, "ts": ts},
            )  # fmt: skip
            conn.execute(
                EvalScore.__table__.insert(),
                {"run_id": run, "case_id": str(i), "evaluator": "k", "value": 1.0, "raw": None,
                 "passed": True, "reason": None, "trace_id": tid, "ts": ts},
            )  # fmt: skip


def _count(engine, model) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model)).scalar_one()


def test_purge_deletes_only_expired_rows(tmp_path):
    engine = _db(tmp_path)
    _seed(engine, 1, "fresh", 2)  # kept everywhere
    _seed(engine, 30, "month", 3)  # spans expire (> 7 d), the rest stays (< 90 d)
    _seed(engine, 120, "old", 4)  # everything expires
    counts = retention.purge(engine, spans_days=7, days=90, now=NOW)
    assert counts == {
        "spans": 7,
        "llm_calls": 4,
        "tasks": 4,
        "eval_scores": 4,
        "eval_runs": 1,
    }
    assert (_count(engine, Span), _count(engine, LlmCall), _count(engine, EvalRun)) == (2, 5, 2)
    assert retention.purge(engine, 7, 90, now=NOW) == dict.fromkeys(counts, 0)  # idempotent


def test_eval_run_with_remaining_scores_is_kept(tmp_path):
    engine = _db(tmp_path)
    _seed(engine, 120, "old", 1)
    with engine.begin() as conn:  # a recent score still points at the old run
        conn.execute(
            EvalScore.__table__.insert(),
            {"run_id": "old", "case_id": "new", "evaluator": "k", "value": 1.0, "raw": None,
             "passed": True, "reason": None, "trace_id": None, "ts": NOW},
        )  # fmt: skip
    counts = retention.purge(engine, 7, 90, now=NOW)
    assert counts["eval_runs"] == 0 and _count(engine, EvalRun) == 1


def test_background_job_runs_and_stops(tmp_path, monkeypatch):
    engine = _db(tmp_path)
    calls = []
    monkeypatch.setattr(retention, "purge", lambda *a, **k: calls.append(a) or {})
    job = retention.RetentionJob(engine, 7, 90, interval_s=0.05)
    job.start()
    time.sleep(0.3)
    job.stop()
    assert len(calls) >= 2
    off = retention.RetentionJob(engine, 7, 90, interval_s=0)
    off.start()
    assert not off._thread.is_alive()


def test_cli_once(tmp_path, monkeypatch, capsys):
    engine = _db(tmp_path)
    _seed(engine, 400, "ancient", 1)
    monkeypatch.setenv("LLMOPS_DB_URL", str(engine.url))
    retention.main(["--once"])
    out = capsys.readouterr().out
    assert "'spans': 1" in out and "'eval_runs': 1" in out
