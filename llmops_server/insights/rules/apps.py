"""App-wide rules: TASK-001 background jobs failing, SILENT-001 app went quiet."""

from __future__ import annotations

from llmops_server.insights import data
from llmops_server.insights import templates as t
from llmops_server.insights.model import HOUR, Ctx, Finding
from llmops_server.insights.rules import rule


@rule("TASK-001", requires=5)
def failing_jobs(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("TASK-001")
    start, end = ctx.window(p["window_min"])
    sums, _ = data.minute_sums(
        ctx.conn, ctx.app, ctx.env, [(start, end)], ["tasks_ok", "tasks_failed"]
    )
    done = sums["tasks_ok"] + sums["tasks_failed"]
    if done < p["min_tasks"] or sums["tasks_failed"] / done < p["min_share"]:
        return []
    share = sums["tasks_failed"] / done
    return [
        Finding(
            rule_id="TASK-001",
            subject="",
            severity="look",
            title=f"{t.per_100(share)} of every 100 background jobs are failing",
            why_it_matters="Work your app hands to the background is not getting done.",
            what_to_check=[
                t.NEWEST_LOG,
                "Check that the worker is running and can reach its database and queue",
                t.AFTER_CHANGE,
            ],
            numbers={"failed_share": round(share, 4), "jobs": done, "window_min": p["window_min"]},
            links=[{"kind": "logs", "label": "See failed requests", "query": {"tab": "failed"}}],
            how_decided=(
                f"{sums['tasks_failed']:.0f} of {done:.0f} background jobs over the last "
                f"{p['window_min']} minutes failed ({t.pct(share)}); the rule flags at least "
                f"{t.pct(p['min_share'])} with at least {p['min_tasks']} jobs."
            ),
        )
    ]


@rule("SILENT-001", requires=3)
def went_quiet(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("SILENT-001")
    if ctx.last_seen is None:
        return []
    last = ctx.last_seen + 60  # end of the newest minute with events
    quiet_s = ctx.now - last
    if quiet_s < p["quiet_min"] * 60 or last < ctx.now - p["active_within_h"] * HOUR:
        return []
    return [
        Finding(
            rule_id="SILENT-001",
            subject="",
            severity="action",
            title=f"{ctx.app} has sent nothing for {t.minutes(quiet_s / 60)}",
            why_it_matters="It may be down, or the toolkit may have stopped sending data.",
            what_to_check=[
                "Check that your app is running",
                "Run llmops doctor in your project folder",
                "Look at your app's own output for messages from the toolkit",
            ],
            numbers={"quiet_min": int(quiet_s // 60)},
            links=[
                {"kind": "requests", "label": "See the last requests", "query": {"tab": "recent"}}
            ],
            how_decided=(
                f"No data has arrived from {ctx.app} for {t.minutes(quiet_s / 60)} (the rule "
                f"flags {p['quiet_min']} minutes or more), and it sent data in the "
                f"{p['active_within_h']} hours before."
            ),
        )
    ]
