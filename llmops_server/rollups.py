"""Per-minute rollups for the product UI, built from raw rows (shared by ingest and backfill).

`Rollups.add(table, row)` takes the same row dicts the DbWriter inserts; `upsert()` adds the
accumulated counts to the rollup tables with INSERT ... ON CONFLICT DO UPDATE (PostgreSQL and
SQLite). Routes are capped at 200 per app; extras collapse to "other" (docs/METRICS.md rule).
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from llmops_server.models_ui import (
    CLIENT_INT,
    HTTP_BOUNDS_MS,
    HTTP_COLS,
    LLM_BOUNDS_MS,
    LLM_COLS,
    MINUTE_INT,
    MODEL_INT,
    ROLLUPS,
    ROUTE_INT,
)
from llmops_server.registry import clean_method, clean_route

ROUTE_LIMIT = 200
_EXEMPT = {"unknown", "other"}
_INSERTS = {"postgresql": pg_insert, "sqlite": sqlite_insert}


def minute(ts: datetime) -> datetime:
    if ts.tzinfo is None:  # SQLite returns naive datetimes; they are UTC
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).replace(second=0, microsecond=0)


def bucket(bounds: tuple[int, ...], value_ms: float) -> int:
    """Index of the first bound >= value (Prometheus `le` semantics); len(bounds) = overflow."""
    return bisect_left(bounds, value_ms)


class RouteCap:
    """Keeps at most ROUTE_LIMIT distinct routes per app. `load(service)` returns routes already
    stored (so the choice survives restarts); without a loader the cap starts empty."""

    def __init__(self, load: Callable[[str], Iterable[str]] | None = None) -> None:
        self._load = load
        self._seen: dict[str, set[str]] = {}

    def __call__(self, service: str, route: str) -> str:
        if route in _EXEMPT:
            return route
        seen = self._seen.get(service)
        if seen is None:
            seen = self._seen[service] = set(self._load(service)) - _EXEMPT if self._load else set()
        if route in seen:
            return route
        if len(seen) < ROUTE_LIMIT:
            seen.add(route)
            return route
        return "other"


class Rollups:
    def __init__(self, cap: RouteCap | None = None) -> None:
        self.cap = cap or RouteCap()
        self.acc: dict[str, dict[tuple, dict[str, float]]] = {name: {} for name in ROLLUPS}

    def _cell(self, table: str, key: tuple) -> dict[str, float]:
        return self.acc[table].setdefault(key, {})

    def _minute(self, row: dict[str, Any], ts_col: str) -> dict[str, float]:
        cell = self._cell("minute_rollups", (row["service"], row["env"], minute(row[ts_col])))
        cell["events"] = cell.get("events", 0) + 1
        return cell

    def add(self, table: str, row: dict[str, Any]) -> None:
        handler = getattr(self, f"_add_{table}", None)
        if handler:
            handler(row)

    def _add_spans(self, row: dict[str, Any]) -> None:
        cell = self._minute(row, "start_ts")
        attrs = row.get("attrs") or {}
        if row["kind"] != "http_server" or "http.status" not in attrs:
            return
        status = int(attrs["http.status"])
        h = HTTP_COLS[bucket(HTTP_BOUNDS_MS, row["duration_ms"])]
        route = self.cap(row["service"], clean_route(str(attrs.get("http.route", ""))))
        method = clean_method(str(attrs.get("http.method", "")))
        rkey = (row["service"], row["env"], minute(row["start_ts"]), route, method)
        for target in (cell, self._cell("route_rollups", rkey)):
            target["requests"] = target.get("requests", 0) + 1
            target[h] = target.get(h, 0) + 1
            if status >= 500:
                target["failed_5xx"] = target.get("failed_5xx", 0) + 1
        if 400 <= status < 500:
            cell["failed_4xx"] = cell.get("failed_4xx", 0) + 1
        client = attrs.get("client.id")
        if isinstance(client, str) and client:  # Guard: SDKs before G0 do not send it
            ua = str(attrs.get("client.ua_family", "other"))[:24]
            klass = f"{max(0, min(status // 100, 9))}xx"  # the column holds 3 characters
            ckey = (*rkey[:3], client[:24], route, klass, ua)
            target = self._cell("client_rollups", ckey)
            target["requests"] = target.get("requests", 0) + 1

    def _add_llm_calls(self, row: dict[str, Any]) -> None:
        cell = self._minute(row, "ts")
        key = (row["service"], row["env"], minute(row["ts"]))
        mkey = (*key, row["provider"], row["model"], row.get("prompt_version") or "")
        model = self._cell("model_rollups", mkey)
        lcol = LLM_COLS[bucket(LLM_BOUNDS_MS, row["latency_ms"])]
        err = 1 if row.get("error") else 0
        for target, calls, errors in (
            (cell, "llm_calls", "llm_errors"),
            (model, "calls", "errors"),
        ):
            target[calls] = target.get(calls, 0) + 1
            target[errors] = target.get(errors, 0) + err
            target[lcol] = target.get(lcol, 0) + 1
            for col in ("input_tokens", "output_tokens"):
                target[col] = target.get(col, 0) + row[col]
            target["cost_usd"] = target.get("cost_usd", 0.0) + row["cost_usd"]

    def _add_tasks(self, row: dict[str, Any]) -> None:
        cell = self._minute(row, "ts")
        col = {"success": "tasks_ok", "failure": "tasks_failed"}.get(row["state"])
        if col:
            cell[col] = cell.get(col, 0) + 1

    def _add_eval_scores(self, row: dict[str, Any]) -> None:
        if row.get("service") is not None:  # backfill joins service/env in; ingest passes them
            self._minute(row, "ts")

    def _add_logs(self, row: dict[str, Any]) -> None:
        self._minute(row, "ts")

    def empty(self) -> bool:
        return not any(self.acc.values())

    def upsert(self, conn: Connection) -> None:
        insert = _INSERTS.get(conn.dialect.name)
        if insert is None:
            raise RuntimeError(f"rollups need PostgreSQL or SQLite, not {conn.dialect.name}")
        ints = {"minute_rollups": MINUTE_INT, "route_rollups": ROUTE_INT}
        ints["model_rollups"] = MODEL_INT
        ints["client_rollups"] = CLIENT_INT
        for name, cells in self.acc.items():
            if not cells:
                continue
            table, key_cols = ROLLUPS[name]
            value_cols = list(ints[name]) + (["cost_usd"] if "cost_usd" in table.c else [])
            rows = [
                {**dict(zip(key_cols, key, strict=True)), **{c: cell.get(c, 0) for c in value_cols}}
                for key, cell in cells.items()
            ]
            stmt = insert(table)
            stmt = stmt.on_conflict_do_update(
                index_elements=list(key_cols),
                set_={c: table.c[c] + stmt.excluded[c] for c in value_cols},
            )
            conn.execute(stmt, rows)
