"""Pure functions that turn trace rows into what the trace page renders (no I/O here)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any


def epoch(value: Any) -> float:
    """Seconds since epoch from a datetime (naive = UTC, as SQLite returns it) or a number."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float(value)


def time_inside(lo: float, hi: float, parts: list[tuple[float, float]]) -> float:
    """How much of [lo, hi] the (start, end) parts cover, overlaps counted once. Used for "time
    waiting for the AI": a judge that scores the reply joins the trace after the response."""
    total, end = 0.0, lo
    for a, z in sorted((max(a, lo), min(z, hi)) for a, z in parts):
        a = max(a, end)
        if z > a:
            total, end = total + z - a, z
    return total


def waterfall(spans: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float, float]:
    """Order spans depth-first (children by start time) and compute bar offsets in percent.

    Spans whose parent is missing from the trace (remote parent, dropped event) become roots.
    Returns (rows, trace_start_epoch, total_duration_ms).
    """
    if not spans:
        return [], 0.0, 0.0
    by_id = {s["span_id"]: s for s in spans}
    children: dict[str, list[dict[str, Any]]] = defaultdict(list)
    roots: list[dict[str, Any]] = []
    for s in spans:
        parent = s.get("parent_id")
        if parent and parent in by_id and parent != s["span_id"]:
            children[parent].append(s)
        else:
            roots.append(s)

    def start(s: dict[str, Any]) -> float:
        return epoch(s["start_ts"])

    t0 = min(start(s) for s in spans)
    t1 = max(start(s) + s["duration_ms"] / 1000 for s in spans)
    total_ms = max((t1 - t0) * 1000, 0.001)

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def visit(s: dict[str, Any], depth: int) -> None:
        if s["span_id"] in seen:  # defensive: cycles in bad data
            return
        seen.add(s["span_id"])
        offset_ms = (start(s) - t0) * 1000
        rows.append(
            {
                **s,
                "depth": depth,
                "offset_ms": offset_ms,
                "left_pct": round(offset_ms / total_ms * 100, 3),
                "width_pct": round(max(s["duration_ms"] / total_ms * 100, 0.4), 3),
                "attrs_items": sorted((s.get("attrs") or {}).items()),
            }
        )
        for child in sorted(children.get(s["span_id"], []), key=start):
            visit(child, depth + 1)

    for root in sorted(roots, key=start):
        visit(root, 0)
    return rows, t0, total_ms


def summary(
    rows: list[dict[str, Any]], llm_calls: list[dict[str, Any]], total_ms: float
) -> dict[str, Any]:
    root = rows[0] if rows else None
    return {
        "root_name": root["name"] if root else "(no spans)",
        "services": sorted({r["service"] for r in rows} | {c["service"] for c in llm_calls}),
        "total_ms": total_ms,
        "span_count": len(rows),
        "error_count": sum(1 for r in rows if r["status"] == "error"),
        "llm_count": len(llm_calls),
        "tokens": sum(c["input_tokens"] + c["output_tokens"] for c in llm_calls),
        "cost_usd": sum(c["cost_usd"] for c in llm_calls),
    }


def attach_logs(
    logs: list[dict[str, Any]], rows: list[dict[str, Any]], t0: float
) -> list[dict[str, Any]]:
    """Sort logs by time and add the owning span's name and the offset from trace start."""
    names = {r["span_id"]: r["name"] for r in rows}
    out = []
    for log in sorted(logs, key=lambda entry: entry["ts"]):
        out.append(
            {
                **log,
                "offset_ms": (log["ts"] - t0) * 1000 if t0 else 0.0,
                "span_name": names.get(log.get("span_id") or "", ""),
            }
        )
    return out
