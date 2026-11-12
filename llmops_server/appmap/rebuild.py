"""Rebuild the app map tables from the raw `spans` / `llm_calls` (backfill, docs/APP_MAP.md 3.2).

Same functions as ingest (`MapAccumulator`), different order: every stored span is read once for the
step rollups, every stored (parent, child) pair once for the arrows, every LLM call once for cost.
Arrows are not resolved batch by batch here: everything is already stored, so each pair is simply
joined and counted once.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Connection, Engine, delete, exists, select
from sqlalchemy.orm import aliased

from llmops_server.appmap.rollup import SPAN_COLS, MapAccumulator, bucket_of
from llmops_server.appmap.steps import StepCap
from llmops_server.models import LlmCall, Span
from llmops_server.models_map import BUCKET_S, step_edges, step_rollups, steps

CHUNK = 20_000
S = Span.__table__
L = LlmCall.__table__


def first_bucket(since: datetime | None) -> datetime | None:
    """The first whole 10-minute bucket at or after `since` (partial buckets are left alone)."""
    if since is None:
        return None
    start = bucket_of(since)
    return start if start >= since.astimezone(timezone.utc) else start + timedelta(seconds=BUCKET_S)


def has_steps(engine: Engine) -> bool:
    with engine.connect() as conn:
        return conn.execute(select(exists().select_from(steps))).scalar_one()


def has_spans(engine: Engine) -> bool:
    with engine.connect() as conn:
        return conn.execute(select(exists().select_from(S))).scalar_one()


def stored_steps(conn: Connection, service: str, env: str) -> list[str]:
    stmt = select(steps.c.step_id).where(steps.c.service == service, steps.c.env == env)
    return list(conn.execute(stmt).scalars())


def _stream(conn: Connection, stmt) -> Iterator[dict[str, Any]]:
    # yield_per on the statement only: on the connection it would turn the INSERTs into cursors
    for row in conn.execute(stmt.execution_options(yield_per=CHUNK)).mappings():
        yield dict(row)


def rebuild(conn: Connection, since: datetime | None = None) -> dict[str, int]:
    """Recompute step rollups and arrows from `since` on (everything when None)."""
    start = first_bucket(since)
    for table in (step_rollups, step_edges):
        stmt = delete(table) if start is None else delete(table).where(table.c.bucket_ts >= start)
        conn.execute(stmt)
    cap = StepCap(lambda service, env: stored_steps(conn, service, env))
    counts = {"spans": 0, "arrows": 0, "llm_calls": 0}

    def only(stmt, col):
        return stmt if start is None else stmt.where(col >= start)

    acc = MapAccumulator(cap)
    for row in _stream(conn, only(select(*SPAN_COLS), S.c.start_ts).order_by(S.c.start_ts)):
        acc.add_span(row)
        counts["spans"] += 1
        if counts["spans"] % CHUNK == 0:
            acc.upsert(conn)
            acc = MapAccumulator(cap)
    acc.upsert(conn)

    parent, child = aliased(S, name="p"), aliased(S, name="c")
    pairs = select(
        *[parent.c[c.name].label("p_" + c.name) for c in SPAN_COLS],
        *[child.c[c.name].label("c_" + c.name) for c in SPAN_COLS],
    ).join(
        parent, (parent.c.trace_id == child.c.trace_id) & (parent.c.span_id == child.c.parent_id)
    )
    acc = MapAccumulator(cap)
    for row in _stream(conn, only(pairs, child.c.start_ts)):
        p = {c.name: row["p_" + c.name] for c in SPAN_COLS}
        c = {c.name: row["c_" + c.name] for c in SPAN_COLS}
        acc.add_edge(acc._ref(p), acc._ref(c), c)
        counts["arrows"] += 1
        if counts["arrows"] % CHUNK == 0:
            acc.upsert(conn)
            acc = MapAccumulator(cap)
    acc.upsert(conn)

    calls = select(L.c.trace_id, L.c.span_id, L.c.cost_usd, L.c.input_tokens, L.c.output_tokens)
    calls = calls.add_columns(*[S.c[c.name].label("s_" + c.name) for c in SPAN_COLS])
    calls = calls.join(S, (S.c.trace_id == L.c.trace_id) & (S.c.span_id == L.c.span_id))
    acc = MapAccumulator(cap)
    for row in _stream(conn, only(calls, S.c.start_ts)):
        span = {c.name: row["s_" + c.name] for c in SPAN_COLS}
        acc.add_llm(row, {(row["trace_id"], row["span_id"]): span})
        counts["llm_calls"] += 1
        if counts["llm_calls"] % CHUNK == 0:
            acc.upsert(conn)
            acc = MapAccumulator(cap)
    acc.upsert(conn)
    return counts


def rebuild_if_empty(engine: Engine) -> dict[str, int] | None:
    """First start after upgrading: build the map from the spans that are already stored."""
    if has_steps(engine) or not has_spans(engine):
        return None
    with engine.begin() as conn:
        return rebuild(conn)
