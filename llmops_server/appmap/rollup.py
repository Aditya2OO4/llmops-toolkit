"""Count steps and arrows at ingest (docs/APP_MAP.md section 3.2), kept out of rollups.py.

`MapAccumulator` is fed with the span and LLM rows a DbWriter batch actually inserted (a retried
span was not inserted, so it is not counted twice) and writes step rollups, arrows and the
`steps` rows in the same transaction. An arrow is counted by whichever of its two spans arrives
second: the child finishes (and is sent) before its parent, so both orders happen.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Connection, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.appmap.steps import Step, StepCap, is_publish, step_for_span
from llmops_server.models import Span
from llmops_server.models_map import BUCKET_S, STEP_INT, step_edges, step_rollups, steps
from llmops_server.models_ui import HTTP_BOUNDS_MS, HTTP_COLS
from llmops_server.rollups import bucket as hist_bucket

_INSERTS = {"postgresql": pg_insert, "sqlite": sqlite_insert}
S = Span.__table__.c
SPAN_COLS = (S.trace_id, S.span_id, S.parent_id, S.service, S.env, S.kind, S.name, S.start_ts)
SPAN_COLS += (S.duration_ms, S.status, S.attrs)
Ref = tuple[str, str, Step]  # (service, env, the step)


def aware(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def bucket_of(ts: datetime) -> datetime:
    t = int(aware(ts).timestamp())
    return datetime.fromtimestamp(t - t % BUCKET_S, tz=timezone.utc)


class MapAccumulator:
    def __init__(self, cap: StepCap | None = None) -> None:
        self.cap = cap or StepCap()
        self.refs: dict[tuple[str, str], Ref | None] = {}  # (trace_id, span_id) -> step, this batch
        self.starts: dict[tuple[str, str], datetime] = {}
        self.steps: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.cells: dict[tuple, dict[str, float]] = {}
        self.edges: dict[tuple, dict[str, float]] = {}

    # -- nodes -------------------------------------------------------------------------------
    def _ref(self, row: dict[str, Any]) -> Ref | None:
        step = step_for_span(row)
        if step is None:
            return None
        return row["service"], row["env"], self.cap(row["service"], row["env"], step)

    def add_span(self, row: dict[str, Any]) -> None:
        ref = self._ref(row)
        key = (row["trace_id"], row["span_id"])
        self.refs[key], self.starts[key] = ref, row["start_ts"]
        if ref is None or is_publish(row):  # a publish adds an arrow, not a call
            return
        service, env, step = ref
        cell = self.cells.setdefault((service, env, bucket_of(row["start_ts"]), step.step_id), {})
        cell["calls"] = cell.get("calls", 0) + 1
        if row["status"] == "error":
            cell["errors"] = cell.get("errors", 0) + 1
        col = HTTP_COLS[hist_bucket(HTTP_BOUNDS_MS, row["duration_ms"])]
        cell[col] = cell.get(col, 0) + 1
        cell["duration_ms_sum"] = cell.get("duration_ms_sum", 0.0) + row["duration_ms"]
        self._note_step(service, env, step, row)

    def _note_step(self, service: str, env: str, step: Step, row: dict[str, Any]) -> None:
        seen = aware(row["start_ts"])
        failed = row["status"] == "error"
        error_type = (row.get("attrs") or {}).get("error.type")
        new = {
            "step": step,
            "first_seen": seen,
            "last_seen": seen,
            "error_ts": seen if failed else None,
            "error_trace": row["trace_id"] if failed else None,
            "error_type": str(error_type)[:100] if failed and error_type else None,
        }
        old = self.steps.get((service, env, step.step_id))
        self.steps[(service, env, step.step_id)] = new if old is None else _merge_new(old, new)

    def add_llm_rows(self, rows: list[dict[str, Any]], lookup: dict[tuple[str, str], dict]) -> None:
        for row in rows:
            self.add_llm(row, lookup)

    def add_llm(self, row: dict[str, Any], lookup: dict[tuple[str, str], dict[str, Any]]) -> None:
        """Cost and tokens go to the step of the span with the same ids (this batch or stored)."""
        key = (row["trace_id"], row["span_id"])
        if key in self.refs:
            ref, start = self.refs[key], self.starts[key]
        elif key in lookup:
            ref, start = self._ref(lookup[key]), lookup[key]["start_ts"]
        else:
            return  # the span never arrived (dropped): there is no step to put the cost on
        if ref is None:
            return
        service, env, step = ref
        cell = self.cells.setdefault((service, env, bucket_of(start), step.step_id), {})
        cell["cost_usd"] = cell.get("cost_usd", 0.0) + row["cost_usd"]
        for col in ("input_tokens", "output_tokens"):
            cell[col] = cell.get(col, 0) + row[col]

    # -- arrows ------------------------------------------------------------------------------
    def add_edge(self, parent: Ref | None, child: Ref | None, child_row: dict[str, Any]) -> None:
        if parent is None or child is None or parent[:2] != child[:2]:
            return  # left out, or an arrow between apps (not drawn in this version)
        if parent[2].step_id == child[2].step_id:
            return  # never from a step to itself (this is also the publish -> task execution pair)
        key = (*child[:2], bucket_of(child_row["start_ts"]), parent[2].step_id, child[2].step_id)
        cell = self.edges.setdefault(key, {})
        cell["calls"] = cell.get("calls", 0) + 1
        if child_row["status"] == "error":
            cell["errors"] = cell.get("errors", 0) + 1
        if not is_publish(child_row):
            cell["duration_ms_sum"] = cell.get("duration_ms_sum", 0.0) + child_row["duration_ms"]

    def resolve_edges(self, conn: Connection, new_spans: list[dict[str, Any]]) -> None:
        """Count each arrow once: parent -> new span, and new span -> children stored earlier."""
        missing = {
            (s["trace_id"], s["parent_id"])
            for s in new_spans
            if s["parent_id"] and (s["trace_id"], s["parent_id"]) not in self.refs
        }
        stored = fetch_spans(conn, list(missing))
        for s in new_spans:
            child = self.refs.get((s["trace_id"], s["span_id"]))
            pkey = (s["trace_id"], s["parent_id"])
            if not s["parent_id"]:
                continue
            parent = self.refs[pkey] if pkey in self.refs else self._ref_of(stored.get(pkey))
            self.add_edge(parent, child, s)
        mine = [(s["trace_id"], s["span_id"]) for s in new_spans]
        children = _fetch_children(conn, mine)
        for row in children:
            if (row["trace_id"], row["span_id"]) in self.refs:
                continue  # inside this batch: already counted from the child's side above
            parent = self.refs.get((row["trace_id"], row["parent_id"]))
            self.add_edge(parent, self._ref(row), row)

    def _ref_of(self, row: dict[str, Any] | None) -> Ref | None:
        return self._ref(row) if row is not None else None

    # -- storing -----------------------------------------------------------------------------
    def empty(self) -> bool:
        return not (self.steps or self.cells or self.edges)

    def upsert(self, conn: Connection) -> None:
        insert = _INSERTS.get(conn.dialect.name)
        if insert is None:
            raise RuntimeError(f"the app map needs PostgreSQL or SQLite, not {conn.dialect.name}")
        _upsert_steps(conn, insert, self.steps)
        cell_keys = ("service", "env", "bucket_ts", "step_id")
        cell_cols = (*STEP_INT, "duration_ms_sum", "cost_usd")
        _add_counts(conn, insert, step_rollups, self.cells, cell_keys, cell_cols)
        edge_keys = ("service", "env", "bucket_ts", "parent_step", "child_step")
        _add_counts(conn, insert, step_edges, self.edges, edge_keys, EDGE_COLS)


EDGE_COLS = ("calls", "errors", "duration_ms_sum")


def _merge_new(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    out = {**old, "first_seen": min(old["first_seen"], new["first_seen"])}
    if new["last_seen"] >= old["last_seen"]:
        out |= {"last_seen": new["last_seen"], "step": new["step"]}
    if new["error_ts"] and (not old["error_ts"] or new["error_ts"] >= old["error_ts"]):
        out |= {k: new[k] for k in ("error_ts", "error_trace", "error_type")}
    return out


def fetch_spans(conn: Connection, keys: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """Stored spans by (trace_id, span_id)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for i in range(0, len(keys), 400):  # stay under SQLite's bound-parameter limit
        where = tuple_(S.trace_id, S.span_id).in_(keys[i : i + 400])
        for r in conn.execute(select(*SPAN_COLS).where(where)).mappings():
            out[(r["trace_id"], r["span_id"])] = dict(r)
    return out


def _fetch_children(conn: Connection, pairs: list[tuple[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in range(0, len(pairs), 400):  # stay under the bound-parameter limits of SQLite
        chunk = pairs[i : i + 400]
        where = tuple_(S.trace_id, S.parent_id).in_(chunk)
        out += [dict(r) for r in conn.execute(select(*SPAN_COLS).where(where)).mappings()]
    return out


def _upsert_steps(
    conn: Connection, insert, found: dict[tuple[str, str, str], dict[str, Any]]
) -> None:
    if not found:
        return
    existing = {
        (r["service"], r["env"], r["step_id"]): dict(r)
        for r in conn.execute(
            select(steps).where(
                tuple_(steps.c.service, steps.c.env, steps.c.step_id).in_(list(found))
            )
        ).mappings()
    }
    now = datetime.now(timezone.utc)
    rows = []
    for key, f in found.items():
        step, old = f["step"], existing.get(key)
        row = {
            "service": key[0], "env": key[1], "step_id": key[2], "kind": step.kind, "key": step.key,
            "title": step.title[:300], "detail": step.detail, "label": step.label,
            "function": step.function, "file": step.file, "line": step.line,
            "code_seen_at": now if step.function else None,
            "first_seen": f["first_seen"], "last_seen": f["last_seen"],
            "last_error_ts": f["error_ts"], "last_error_trace_id": f["error_trace"],
            "last_error_type": f["error_type"],
        }  # fmt: skip
        if old is not None:
            row = _keep_old(row, old)
        rows.append(row)
    stmt = insert(steps)
    cols = [c.name for c in steps.columns if c.name not in ("service", "env", "step_id")]
    conn.execute(
        stmt.on_conflict_do_update(
            index_elements=["service", "env", "step_id"], set_={c: stmt.excluded[c] for c in cols}
        ),
        rows,
    )


def _keep_old(new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    """Newest values win, but nothing already known is lost (an old SDK adds no location)."""
    out = dict(new)
    out["first_seen"] = min(aware(new["first_seen"]), aware(old["first_seen"]))
    newer = aware(new["last_seen"]) >= aware(old["last_seen"])
    out["last_seen"] = max(aware(new["last_seen"]), aware(old["last_seen"]))
    if not newer:
        for k in ("title", "detail", "label", "function", "file", "line"):
            out[k] = old[k]
    for k in ("detail", "label", "function", "file", "line", "code_seen_at"):
        if out[k] is None:
            out[k] = old[k]
    if old["last_error_ts"] and (
        new["last_error_ts"] is None or aware(old["last_error_ts"]) > aware(new["last_error_ts"])
    ):
        for k in ("last_error_ts", "last_error_trace_id", "last_error_type"):
            out[k] = old[k]
    return out


def _add_counts(conn, insert, table, cells, key_cols, value_cols) -> None:
    if not cells:
        return
    rows = [
        {**dict(zip(key_cols, key, strict=True)), **{c: cell.get(c, 0) for c in value_cols}}
        for key, cell in cells.items()
    ]
    stmt = insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=list(key_cols), set_={c: table.c[c] + stmt.excluded[c] for c in value_cols}
    )
    conn.execute(stmt, rows)
