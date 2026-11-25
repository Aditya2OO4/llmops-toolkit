"""Request rules: ERR-001 failing route, ERR-002 new error message, SLOW-001/002 slowness."""

from __future__ import annotations

import hashlib
import re

from llmops_server.api_ui.queries import percentile
from llmops_server.insights import data
from llmops_server.insights import templates as t
from llmops_server.insights.model import Ctx, Finding
from llmops_server.insights.rules import rule
from llmops_server.models_ui import HTTP_COLS

_MASKS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b", re.I), "<hash>"),
    (re.compile(r"\d+(\.\d+)?"), "<n>"),
]


def normalize(message: str) -> str:
    """Error fingerprint text: ids, hashes and numbers masked, so "order 17" == "order 18"."""
    for pattern, repl in _MASKS:
        message = pattern.sub(repl, message)
    return message.strip()


def _failed_link(route: str) -> dict:
    return {
        "kind": "requests",
        "label": "See failed requests",
        "query": {"tab": "failed", "route": route},
    }


@rule("ERR-001", requires=4)
def failing_route(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("ERR-001")
    start, end = ctx.window(p["window_min"])
    usual = ctx.usual(start, end)
    if usual is None:
        return []
    cols = ["requests", "failed_5xx"]
    now = data.route_sums(ctx.conn, ctx.app, ctx.env, [(start, end)], cols)
    before = data.route_sums(ctx.conn, ctx.app, ctx.env, usual.windows, cols)
    out = []
    for route, cur in now.items():
        old = before.get(route)
        if cur["requests"] < p["min_requests"] or not old or not old["requests"]:
            continue
        share, usual_share = (
            cur["failed_5xx"] / cur["requests"],
            old["failed_5xx"] / old["requests"],
        )
        if share < p["min_share"] or share < p["min_factor"] * usual_share:
            continue
        critical = share >= p["critical_share"]
        title, why = t.failing_route(route, share, critical)
        out.append(
            Finding(
                rule_id="ERR-001",
                subject=route,
                severity="action" if critical else "look",
                critical=critical,
                title=title,
                why_it_matters=why,
                what_to_check=[t.OPEN_STORY, t.NEWEST_LOG, t.AFTER_CHANGE],
                numbers={
                    "failed_share": round(share, 4),
                    "usual_share": round(usual_share, 4),
                    "window_min": p["window_min"],
                    "requests": cur["requests"],
                },
                links=[_failed_link(route)],
                how_decided=(
                    f"Failed requests to {route} over the last {p['window_min']} minutes "
                    f"({t.pct(share)}) are at least {t.pct(p['min_share'])} and at least "
                    f"{p['min_factor']} times the usual ({t.pct(usual_share)}), with "
                    f"{cur['requests']:.0f} requests. Usual is {usual.words}."
                ),
            )
        )
    return out


@rule("ERR-002", requires=4)
def new_error(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("ERR-002")
    recent = ctx.now - p["new_within_min"] * 60
    groups: dict[str, list] = {}  # fingerprint -> [first ts, last ts, recent count, newest message]
    since = ctx.now - 7 * 86_400  # the logs copy keeps 7 days
    for msg, first, last, n in data.error_messages(ctx.conn, ctx.app, ctx.env, since, recent):
        g = groups.setdefault(normalize(msg), [first, last, 0, msg])
        g[0] = min(g[0], first)
        if last >= g[1]:
            g[1], g[3] = last, msg
        g[2] += n
    new = [(k, g) for k, g in groups.items() if g[0] >= recent and g[2] >= p["min_count"]]
    new.sort(key=lambda kg: kg[1][1], reverse=True)
    out = []
    for key, (first, _, count, msg) in new[: p["max_findings"]]:
        ago = (ctx.now - first) / 60
        out.append(
            Finding(
                rule_id="ERR-002",
                subject=hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:16],
                severity="look",
                title=t.new_error(msg, count),
                why_it_matters="Something started failing that has not failed before.",
                what_to_check=[
                    "Read the full message in a failed request's story",
                    "Check what changed in the last hour: a deploy, a prompt or a setting",
                ],
                numbers={"count": count, "first_seen_min_ago": round(ago, 1)},
                links=[
                    {"kind": "logs", "label": "See failed requests", "query": {"tab": "failed"}}
                ],
                how_decided=(
                    f"This error message was first seen {t.minutes(ago)} ago (less than "
                    f"{p['new_within_min']} minutes) and appeared {count} times. Numbers and ids "
                    "are ignored when comparing messages."
                ),
            )
        )
    return out


@rule("SLOW-001", requires=4)
def slow_route(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("SLOW-001")
    start, end = ctx.window(p["window_min"])
    usual = ctx.usual(start, end)
    if usual is None:
        return []
    cols = ["requests", *HTTP_COLS]
    now = data.route_sums(ctx.conn, ctx.app, ctx.env, [(start, end)], cols)
    before = data.route_sums(ctx.conn, ctx.app, ctx.env, usual.windows, cols)
    out = []
    for route, cur in now.items():
        old = before.get(route)
        if cur["requests"] < p["min_requests"] or not old or not old["requests"]:
            continue
        slow = percentile([cur[c] for c in HTTP_COLS], 0.95)
        usual_slow = percentile([old[c] for c in HTTP_COLS], 0.95)
        if not slow or not usual_slow:
            continue
        if slow < p["min_factor"] * usual_slow or slow < p["min_slow_ms"]:
            continue
        out.append(
            Finding(
                rule_id="SLOW-001",
                subject=route,
                severity="look",
                title=t.slow_route(route, slow, usual_slow),
                why_it_matters=f"Some people wait much longer than usual on {route}.",
                what_to_check=[
                    "Open one of the slowest requests and see which step takes longest",
                    "Check the AI model's speed on AI usage",
                ],
                numbers={
                    "slow_ms": round(slow),
                    "usual_slow_ms": round(usual_slow),
                    "window_min": p["window_min"],
                    "requests": cur["requests"],
                },
                links=[
                    {
                        "kind": "requests",
                        "label": "See the slowest requests",
                        "query": {"tab": "slowest", "route": route},
                    }
                ],
                how_decided=(
                    f"The slowest 1 in 20 requests to {route} over {p['window_min']} minutes took "
                    f"about {t.seconds(slow)}, at least {p['min_factor']} times the usual "
                    f"{t.seconds(usual_slow)} and at least {t.seconds(p['min_slow_ms'])}, with "
                    f"{cur['requests']:.0f} requests. Usual is {usual.words}. Times are "
                    "approximate."
                ),
            )
        )
    return out


@rule("SLOW-002", requires=6)
def waiting_on_ai(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("SLOW-002")
    start, end = ctx.window(p["window_min"])
    total, slowest = data.slowest_requests(ctx.conn, ctx.app, ctx.env, start, end, 0.05)
    if total < p["min_requests"] or not slowest:
        return []
    waited = sum(d for _, d in slowest)
    share = data.llm_time(ctx.conn, [tid for tid, _ in slowest]) / waited if waited else 0.0
    if share < p["min_ai_share"]:
        return []
    return [
        Finding(
            rule_id="SLOW-002",
            subject="",
            severity="fyi",
            title=f"The slowest requests spend {share * 100:.0f}% of their time waiting for the AI",
            why_it_matters="A faster or smaller AI model would help these requests the most.",
            what_to_check=[
                "See which model is slowest on AI usage",
                "Open one of the slowest requests and look at its AI step",
            ],
            numbers={"ai_share": round(share, 3), "requests": len(slowest), "total": total},
            links=[{"kind": "ai", "label": "Open AI usage", "query": {}}],
            how_decided=(
                f"Among the slowest 1 in 20 requests over the last {p['window_min']} minutes "
                f"({len(slowest)} of {total}), {t.pct(share)} of the time was spent waiting for "
                f"the AI model (at least {t.pct(p['min_ai_share'])})."
            ),
        )
    ]
