"""Totals per step for a time range: what the code map lays on its parts (docs/APP_MAP.md Part 2).

Reads only `steps` and `step_rollups` by their key prefix, like read.py: never the raw spans.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, func, select

from llmops_server.api_ui import queries as q
from llmops_server.models_map import step_rollups, steps
from llmops_server.models_ui import HTTP_BOUNDS_MS, HTTP_COLS

R = step_rollups.c
SUMS = ("calls", "errors", "cost_usd", "input_tokens", "output_tokens", *HTTP_COLS)


@dataclass(frozen=True)
class RuntimeStep:
    step_id: str
    kind: str
    key: str
    title: str
    function: str | None
    calls: int
    errors: int
    typical_ms: float | None
    slow_ms: float | None
    cost_usd: float
    input_tokens: int
    output_tokens: int


def _ms(counts: list[float], share: float) -> float | None:
    p = q.percentile(counts, share, HTTP_BOUNDS_MS)
    return round(p, 1) if p is not None else None


def totals(conn: Connection, service: str, env: str, start: float, end: float) -> list[RuntimeStep]:
    """Every step that ran at least once in [start, end)."""
    cols = [func.coalesce(func.sum(R[c]), 0).label(c) for c in SUMS]
    window = select(R.step_id, *cols).where(
        R.service == service, R.env == env, R.bucket_ts >= q.dt(start), R.bucket_ts < q.dt(end)
    )
    sums = {r["step_id"]: r for r in conn.execute(window.group_by(R.step_id)).mappings()}
    S = steps.c
    known = select(S.step_id, S.kind, S.key, S.title, S.function).where(
        S.service == service, S.env == env
    )
    out = []
    for k in conn.execute(known).mappings():
        w = sums.get(k["step_id"])
        if not w or not w["calls"]:
            continue
        hist = [float(w[c]) for c in HTTP_COLS]
        out.append(
            RuntimeStep(
                step_id=k["step_id"],
                kind=k["kind"],
                key=k["key"],
                title=k["title"],
                function=k["function"],
                calls=int(w["calls"]),
                errors=int(w["errors"]),
                typical_ms=_ms(hist, 0.5),
                slow_ms=_ms(hist, 0.95),
                cost_usd=round(float(w["cost_usd"]), 6),
                input_tokens=int(w["input_tokens"]),
                output_tokens=int(w["output_tokens"]),
            )
        )
    return sorted(out, key=lambda s: (s.kind, s.key))
