"""Synthetic events for insights tests. They go through the real ingest path, so the rules read
the same rollups and raw rows a running server would have."""

from __future__ import annotations

import itertools

from llmops_server.insights import evaluator
from llmops_server.insights.config import load
from llmops_server.insights.model import Ctx, Finding
from llmops_server.insights.rules import RULES
from tests.test_ui_rollups import post

NOW = 1_760_101_200.0  # a whole minute
APP, ENV = "shop", "test"
_ids = itertools.count(1)


def _base(app: str = APP, env: str = ENV) -> dict:
    return {"service": app, "env": env}


def http(ts: float, route: str = "/apply", status: int = 200, dur: float = 40.0, **kw) -> dict:
    n = next(_ids)
    return {
        **_base(**kw),
        "type": "span",
        "trace_id": f"{n:032x}",
        "span_id": f"{n:016x}",
        "parent_id": None,
        "name": f"POST {route}",
        "kind": "http_server",
        "start_ts": ts,
        "duration_ms": dur,
        "status": "ok" if status < 500 else "error",
        "attrs": {"http.route": route, "http.method": "POST", "http.status": status},
    }


def ai_step(parent: dict, dur: float) -> dict:
    n = next(_ids)
    return {
        **{k: parent[k] for k in ("service", "env", "trace_id")},
        "type": "span",
        "span_id": f"{n:016x}",
        "parent_id": parent["span_id"],
        "name": "chat",
        "kind": "llm",
        "start_ts": parent["start_ts"],
        "duration_ms": dur,
        "status": "ok",
        "attrs": {},
    }


def llm(ts: float, cost: float = 0.001, error: str | None = None, tokens: int = 500, **kw) -> dict:
    n = next(_ids)
    return {
        **_base(**kw),
        "type": "llm",
        "ts": ts,
        "trace_id": f"{n:032x}",
        "span_id": f"{n:016x}",
        "provider": "groq",
        "model": "llama-3.3-70b",
        "prompt_version": "v1",
        "input_tokens": tokens,
        "output_tokens": 100,
        "cost_usd": cost,
        "latency_ms": 900,
        "ttft_ms": None,
        "streaming": False,
        "error": error,
    }


def log(ts: float, msg: str, level: str = "ERROR", **kw) -> dict:
    return {
        **_base(**kw),
        "type": "log",
        "ts": ts,
        "trace_id": None,
        "span_id": None,
        "level": level,
        "msg": msg,
        "logger": "app",
        "fields": {},
    }


def task(ts: float, state: str = "success", **kw) -> dict:
    return {
        **_base(**kw),
        "type": "task",
        "ts": ts,
        "task": "send_email",
        "state": state,
        "duration_ms": 50,
        "retries": 0,
        "queue": "default",
        "trace_id": None,
    }


def evals(
    ts: float, run_id: str, version: str, value: float, cases: int, mode: str = "offline", **kw
) -> list[dict]:
    return [
        {
            **_base(**kw),
            "type": "eval",
            "ts": ts + i,
            "run_id": run_id,
            "case_id": f"q{i}",
            "evaluator": "faithfulness",
            "value": value,
            "raw": None,
            "passed": value >= 0.5,
            "reason": None,
            "prompt_version": version,
            "mode": mode,
            "trace_id": None,
            "git_sha": None,
        }
        for i in range(cases)
    ]


def every(start: float, end: float, n: int) -> list[float]:
    """n timestamps spread evenly over [start, end)."""
    return [start + (end - start) * i / n for i in range(n)]


def send(client, events: list[dict]) -> None:
    for i in range(0, len(events), 400):
        post(client, events[i : i + 400])


def run_rule(client, rule_id: str, now: float = NOW, app: str = APP, env: str = ENV, cfg=None):
    """Findings of one rule, evaluated directly (no store)."""
    from llmops_server.api_ui import queries as q

    cfg = cfg or load()
    with client.app.state.engine.connect() as conn:
        first = q.first_seen(conn, app, env)
        last = q.last_seen(conn, app, env) if first is not None else None
        ctx = Ctx(conn=conn, app=app, env=env, now=now, first_seen=first, last_seen=last, cfg=cfg)
        found: list[Finding] = RULES[rule_id].fn(ctx)
    return found


def evaluate(client, now: float = NOW, cfg=None) -> int:
    return evaluator.evaluate(client.app.state.engine, cfg or load(), now)
