"""Eval gauges: offline = mean of the latest run, online = rolling 15-minute window."""

from __future__ import annotations

from collections import deque

from prometheus_client import Gauge

from llmops_server.registry import REGISTRY, cap
from llmops_server.schemas import EvalEvent

WINDOW_S = 15 * 60
_LABELS = ["service", "env", "evaluator", "prompt_version", "mode"]
eval_score = Gauge("llmops_eval_score", "Mean normalised eval score.", _LABELS, registry=REGISTRY)
eval_pass_rate = Gauge(
    "llmops_eval_pass_rate", "Share of passed evals.", _LABELS, registry=REGISTRY
)

_offline: dict[tuple, list] = {}  # key -> [run_id, sum, passed, n]
_online: dict[tuple, deque] = {}  # key -> deque[(ts, value, passed)]


def observe_eval(e: EvalEvent) -> None:
    evaluator = cap(e.service, "evaluator", e.evaluator, 100)
    version = cap(e.service, "prompt_version", e.prompt_version, 100)
    key = (e.service, e.env, evaluator, version, e.mode)
    if e.mode == "offline":
        st = _offline.get(key)
        if st is None or st[0] != e.run_id:
            st = _offline[key] = [e.run_id, 0.0, 0, 0]
        st[1] += e.value
        st[2] += int(e.passed)
        st[3] += 1
        mean, rate = st[1] / st[3], st[2] / st[3]
    else:
        window = _online.setdefault(key, deque())
        window.append((e.ts, e.value, e.passed))
        newest = max(t for t, _, _ in window)
        while window and window[0][0] < newest - WINDOW_S:
            window.popleft()
        mean = sum(v for _, v, _ in window) / len(window)
        rate = sum(1 for _, _, p in window if p) / len(window)
    eval_score.labels(*key).set(mean)
    eval_pass_rate.labels(*key).set(rate)
