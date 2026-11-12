"""Build the App map answer from the step tables (docs/APP_MAP.md sections 3.2 to 3.5).

Reads only `steps`, `step_rollups` and `step_edges` by their key prefix: never the raw spans.
Everything derived (own time, cost passed up, entries, highlights) is computed here, so the UI
adds no business logic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Connection, func, select

from llmops_server.api_ui import queries as q
from llmops_server.api_ui.models import Range
from llmops_server.api_ui.models_map import (
    AppMap,
    CodeLocation,
    Hidden,
    Highlights,
    LastFailure,
    MapEdge,
    MapStep,
)
from llmops_server.api_ui.step_names import MAP_KIND_LABELS
from llmops_server.models_map import step_edges, step_rollups, steps
from llmops_server.models_ui import HTTP_BOUNDS_MS, HTTP_COLS
from llmops_server.ui_view import epoch

LEARNING_REQUESTS = 20  # fewer requests than this in the range: "still learning"
LEARNING_AGE_S = 600  # the first event is younger than this: "still learning"
FAILING_MIN_RATIO = 0.05  # a step is "failing" when at least this share of its calls failed
R = step_rollups.c
E = step_edges.c
SUM_COLS = ("calls", "errors", "duration_ms_sum", "cost_usd", *HTTP_COLS)


def _window(conn: Connection, service: str, env: str, start: float, end: float) -> dict[str, dict]:
    cols = [func.coalesce(func.sum(R[c]), 0).label(c) for c in SUM_COLS]
    stmt = select(R.step_id, *cols).where(
        R.service == service, R.env == env, R.bucket_ts >= q.dt(start), R.bucket_ts < q.dt(end)
    )
    return {r["step_id"]: dict(r) for r in conn.execute(stmt.group_by(R.step_id)).mappings()}


def _edges(conn: Connection, service: str, env: str, start: float, end: float) -> list[dict]:
    stmt = select(
        E.parent_step,
        E.child_step,
        func.sum(E.calls).label("calls"),
        func.sum(E.errors).label("errors"),
        func.sum(E.duration_ms_sum).label("duration"),
    ).where(E.service == service, E.env == env, E.bucket_ts >= q.dt(start), E.bucket_ts < q.dt(end))
    stmt = stmt.group_by(E.parent_step, E.child_step)
    return [dict(r) for r in conn.execute(stmt).mappings()]


def _typical(w: dict[str, Any] | None) -> float | None:
    if not w:
        return None
    p = q.percentile([w[c] for c in HTTP_COLS], 0.5, HTTP_BOUNDS_MS)
    return round(p, 1) if p is not None else None


@dataclass
class Graph:
    """Arrows of the range, indexed the ways the derived numbers need."""

    incoming: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    outgoing_ms: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    children: dict[str, list[tuple[str, int]]] = field(default_factory=lambda: defaultdict(list))
    memo: dict[str, float] = field(default_factory=dict)

    def add(self, e: dict[str, Any]) -> None:
        self.incoming[e["child_step"]] += int(e["calls"])
        self.outgoing_ms[e["parent_step"]] += float(e["duration"] or 0)
        self.children[e["parent_step"]].append((e["child_step"], int(e["calls"])))

    def cost_below(self, step_id: str, own: dict[str, float], path: tuple[str, ...] = ()) -> float:
        """Cost of the steps underneath, passed up in proportion to calls (estimate if shared)."""
        if step_id in self.memo:
            return self.memo[step_id]
        total = 0.0
        for child, calls in self.children.get(step_id, ()):
            if child in path or child == step_id:
                continue  # a loop in the data: never recurse forever
            share = min(1.0, calls / self.incoming[child]) if self.incoming.get(child) else 0.0
            below = self.cost_below(child, own, (*path, step_id))
            total += (own.get(child, 0.0) + below) * share
        self.memo[step_id] = total
        return total


def _failure(k: dict[str, Any], now: float, retention_days: float) -> LastFailure | None:
    if k["last_error_ts"] is None:
        return None
    ts = epoch(k["last_error_ts"])
    fresh = ts >= now - retention_days * 86400  # older: the request page is gone
    trace = k["last_error_trace_id"] if fresh else None
    return LastFailure(ts=ts, trace_id=trace, error_type=k["last_error_type"])


def _code(k: dict[str, Any]) -> CodeLocation | None:
    if not (k["function"] and k["file"] and k["line"]):
        return None
    seen = epoch(k["code_seen_at"] or k["last_seen"])
    return CodeLocation(function=k["function"], file=k["file"], line=k["line"], seen_at=seen)


@dataclass
class Period:
    """What the previous period can say; everything is None when the app is too young for one."""

    known: bool
    rows: dict[str, dict]

    def calls(self, sid: str) -> int | None:
        if not self.known:
            return None
        return int(self.rows[sid]["calls"]) if sid in self.rows else 0

    def failed_ratio(self, sid: str) -> float | None:
        w = self.rows.get(sid)
        if not self.known or not w or not w["calls"]:
            return None
        return round(int(w["errors"]) / int(w["calls"]), 4)

    def typical(self, sid: str) -> float | None:
        return _typical(self.rows.get(sid)) if self.known else None

    def cost(self, sid: str) -> float | None:
        if not self.known:
            return None
        return round(float(self.rows[sid]["cost_usd"]), 6) if sid in self.rows else 0.0


def build(
    conn: Connection,
    service: str,
    env: str,
    rng: Range,
    now: float,
    limit: int,
    span_retention_days: float = 7,
) -> AppMap:
    length = q.RANGES[rng]
    start = now - length
    stored = conn.execute(select(steps).where(steps.c.service == service, steps.c.env == env))
    known = {r["step_id"]: dict(r) for r in stored.mappings()}
    if not known:
        return _empty(service, env, rng, now)
    cur = _window(conn, service, env, start, now)
    oldest = min(epoch(r["first_seen"]) for r in known.values())
    before = Period(oldest <= start, _window(conn, service, env, start - length, start))
    arrows = [
        e
        for e in _edges(conn, service, env, start, now)
        if e["parent_step"] in known and e["child_step"] in known
    ]
    live = {sid: w for sid, w in cur.items() if sid in known and w["calls"] > 0}

    graph = Graph()
    for e in arrows:
        graph.add(e)
    own_ms = {s: max(0.0, w["duration_ms_sum"] - graph.outgoing_ms[s]) for s, w in live.items()}
    total_own = sum(own_ms.values())
    own_cost = {sid: float(w["cost_usd"]) for sid, w in live.items()}

    out = []
    for sid, w in live.items():
        k, calls, failed = known[sid], int(w["calls"]), int(w["errors"])
        out.append(
            MapStep(
                id=sid,
                kind=k["kind"],
                title=k["title"],
                kind_label=MAP_KIND_LABELS[k["kind"]],
                detail=k["detail"],
                entry=graph.incoming.get(sid, 0) == 0,
                code=_code(k),
                calls=calls,
                previous_calls=before.calls(sid),
                failed=failed,
                failed_ratio=round(failed / calls, 4),
                previous_failed_ratio=before.failed_ratio(sid),
                typical_ms=_typical(w),
                previous_typical_ms=before.typical(sid),
                approx=True,
                time_share=round(own_ms[sid] / total_own, 4) if total_own else 0.0,
                cost_usd=round(own_cost[sid], 6),
                previous_cost_usd=before.cost(sid),
                cost_below_usd=round(graph.cost_below(sid, own_cost), 6),
                last_failure=_failure(k, now, span_retention_days),
                first_seen=epoch(k["first_seen"]),
                last_seen=epoch(k["last_seen"]),
            )
        )
    requests = sum(s.calls for s in out if s.kind == "http_server")
    learning = requests < LEARNING_REQUESTS or now - oldest < LEARNING_AGE_S
    return _answer(service, env, rng, now, out, arrows, limit, requests, learning)


def _answer(service, env, rng, now, all_steps, arrows, limit, requests, learning) -> AppMap:
    failing = [s for s in all_steps if s.failed and s.failed_ratio >= FAILING_MIN_RATIO]
    worst = max(failing, key=lambda s: (s.failed_ratio, s.failed), default=None)
    ranked = sorted(all_steps, key=lambda s: (-s.time_share, -s.cost_usd, -s.failed, s.title))
    keep = ranked[:limit]
    if worst is not None and worst not in keep:
        keep = [*keep[: max(0, limit - 1)], worst]  # a failing step is never cut
    ids = {s.id for s in keep}
    shown = [
        MapEdge(
            **{"from": e["parent_step"], "to": e["child_step"]},
            calls=int(e["calls"]),
            failed=int(e["errors"]),
        )
        for e in arrows
        if e["parent_step"] in ids and e["child_step"] in ids
    ]
    slowest = max(keep, key=lambda s: s.time_share, default=None)
    costly = max((s for s in keep if s.cost_usd > 0), key=lambda s: s.cost_usd, default=None)
    claims = not learning  # "still learning" makes no slowest / costliest claims
    return AppMap(
        app=service,
        env=env,
        range=rng,
        generated_at=now,
        state="learning" if learning else "ok",
        requests=requests,
        highlights=Highlights(
            slowest=slowest.id if claims and slowest and slowest.time_share > 0 else None,
            costliest=costly.id if claims and costly else None,
            failing=worst.id if worst else None,
        ),
        steps=keep,
        edges=shown,
        hidden=Hidden(steps=len(all_steps) - len(keep), edges=len(arrows) - len(shown)),
        explain_available=False,
    )


def _empty(service: str, env: str, rng: Range, now: float) -> AppMap:
    return AppMap(
        app=service,
        env=env,
        range=rng,
        generated_at=now,
        state="empty",
        requests=0,
        highlights=Highlights(slowest=None, costliest=None, failing=None),
        steps=[],
        edges=[],
        hidden=Hidden(steps=0, edges=0),
        explain_available=False,
    )
