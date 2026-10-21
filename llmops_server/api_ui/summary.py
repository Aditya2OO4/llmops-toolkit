"""GET /api/v1/apps/{app}/summary: verdict, Pulse and vitals with their comparisons.

Rules (docs/INSIGHTS.md Sections 4-5): usual = the previous 7 days when at least 3 days of data
exist, otherwise the previous 24 hours; no usual value when neither has data. The verdict comes
from the open, not snoozed findings of the insights engine; silence (no events for 10 minutes) is
checked directly so it holds even when the engine has not run yet.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection

from llmops_server.api_ui import queries as q
from llmops_server.api_ui.models import (
    AiSpend,
    Change,
    Pulse,
    PulseMinute,
    PulseSummary,
    Quality,
    Reliability,
    Speed,
    Summary,
    Verdict,
    Vitals,
)
from llmops_server.insights import store
from llmops_server.models_ui import HTTP_COLS

SILENT_AFTER_S = 600  # SILENT-001: no events for 10 minutes
FAILING_SHARE = 0.02  # a Pulse minute is failing at >= 2% failed requests (ERR-001 floor)
SLOW_FACTOR, SLOW_FLOOR_MS = 2.0, 1000.0  # slow minute: p95 >= 2x usual p95 and >= 1 s
DAY = 86400


def usual_window(first_seen: float, start: float) -> tuple[float, float] | None:
    """[from, to) of the comparison window that has data, or None."""
    lo = start - 7 * DAY if start - first_seen >= 3 * DAY else start - DAY
    lo = max(lo, first_seen)
    return (lo, start) if start - lo >= 60 else None


def _hist(row: dict) -> list[float]:
    return [row[c] for c in HTTP_COLS]


def _pulse(minutes: dict[int, dict], end_minute: int, usual_slow: float | None) -> Pulse:
    out, counts = [], {"normal": 0, "failing": 0, "slow": 0, "silent": 0}
    for ts in range(end_minute - 59 * 60, end_minute + 60, 60):
        row = minutes.get(ts)
        requests = int(row["requests"]) if row else 0
        failed = int(row["failed_5xx"]) if row else 0
        p95 = q.percentile(_hist(row), 0.95) if row else None
        slow = bool(usual_slow and p95 and p95 >= max(SLOW_FACTOR * usual_slow, SLOW_FLOOR_MS))
        if requests == 0:
            counts["silent"] += 1
        elif failed / requests >= FAILING_SHARE:
            counts["failing"] += 1
        elif slow:
            counts["slow"] += 1
        else:
            counts["normal"] += 1
        out.append(PulseMinute(ts=ts, requests=requests, failed=failed, slow=slow))
    return Pulse(minutes=out, summary=PulseSummary(**counts))


def spend(
    cur: dict, usual: dict | None, window: tuple[float, float] | None, length: float
) -> AiSpend:
    """AI spend in the range, per request, and the usual spend for a range this long."""
    usual_cost = None
    if usual and window:
        usual_cost = usual["cost_usd"] * length / (window[1] - window[0])
    requests = int(cur["requests"])
    return AiSpend(
        cost_usd=round(cur["cost_usd"], 6),
        per_request_usd=(cur["cost_usd"] / requests) if requests else None,
        usual_cost_usd=round(usual_cost, 6) if usual_cost is not None else None,
        calls=int(cur["llm_calls"]),
    )


def range_totals(conn: Connection, app: str, env: str, rng: str, now: float):
    """(totals in the range, usual totals or None, usual window or None, range length)."""
    length = q.RANGES[rng]
    start = now - length
    first = q.first_seen(conn, app, env)
    cur = q.totals(conn, app, env, start, now + 60)
    window = usual_window(first, start) if first is not None else None
    usual = q.totals(conn, app, env, *window) if window else None
    return cur, usual, window, length


def level(rows: list[Any]) -> str:
    """docs/INSIGHTS.md Section 4, for open, not snoozed findings."""
    if any(r.critical for r in rows):
        return "critical"
    if any(r.severity in ("action", "look") for r in rows):
        return "attention"
    return "ok"


def _ok_ratio(t: dict) -> float | None:
    return None if not t["requests"] else 1 - t["failed_5xx"] / t["requests"]


def changes(conn: Connection, app: str, env: str, start: float, end: float) -> list[Change]:
    """Prompt versions first used in [start, end), oldest first (markers and "Recent changes")."""
    return [
        Change(ts=ts, kind="prompt_version", label=f"Prompt version {v} started being used")
        for v, ts in q.prompt_versions_first_seen(conn, app, env)
        if start <= ts < end
    ]


def build(conn: Connection, app: str, env: str, rng: str, now: float) -> Summary:
    length = q.RANGES[rng]
    start, end = now - length, now + 60  # include the current, partial minute
    first = q.first_seen(conn, app, env)
    cur = q.totals(conn, app, env, start, end)
    prev = q.totals(conn, app, env, start - length, start)
    window = usual_window(first, start) if first is not None else None
    usual = q.totals(conn, app, env, *window) if window else None
    hist = [cur[c] for c in HTTP_COLS]
    usual_hist = [usual[c] for c in HTTP_COLS] if usual else None
    usual_slow = q.percentile(usual_hist, 0.95) if usual_hist else None

    end_minute = int(now // 60 * 60)
    pulse_rows = q.minutes(conn, app, env, end_minute - 59 * 60, end_minute + 60)
    pulse = _pulse(pulse_rows, end_minute, usual_slow)

    requests = int(cur["requests"])
    vitals = Vitals(
        reliability=Reliability(
            ok_ratio=_ok_ratio(cur), previous_ok_ratio=_ok_ratio(prev), requests=requests
        ),
        speed=Speed(
            typical_ms=q.percentile(hist, 0.5),
            slow_ms=q.percentile(hist, 0.95),
            usual_typical_ms=q.percentile(usual_hist, 0.5) if usual_hist else None,
            usual_slow_ms=usual_slow,
        ),
        ai_spend=spend(cur, usual, window, length),
        quality=(lambda d: Quality(**d) if d else None)(q.quality(conn, app)),
    )

    found = store.visible(conn, app, env, now)  # most severe first
    top = found[0].id if found else None
    if first is None:
        verdict = Verdict(level="no_data")
    else:
        quiet_s = now - (q.last_seen(conn, app, env) + 60)
        verdict = (
            Verdict(level="silent", top_insight_id=top, silent_minutes=max(int(quiet_s // 60), 10))
            if quiet_s >= SILENT_AFTER_S
            else Verdict(level=level(found), top_insight_id=top)
        )

    return Summary(
        app=app,
        env=env,
        range=rng,
        generated_at=now,
        verdict=verdict,
        requests_total=requests,
        pulse=pulse,
        vitals=vitals,
        insights=[store.to_api(r) for r in found[:3]],
        changes=changes(conn, app, env, start, end),
    )
