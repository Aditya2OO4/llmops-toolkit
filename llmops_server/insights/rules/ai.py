"""AI rules: LLM-001 rate limits, LLM-002 timeouts, COST-001 spend spike, COST-002 longer prompt."""

from __future__ import annotations

from llmops_server.insights import data
from llmops_server.insights import templates as t
from llmops_server.insights.model import DAY, Ctx, Finding
from llmops_server.insights.rules import rule

AI_LINK = {"kind": "ai", "label": "Open AI usage", "query": {}}


def _provider_errors(ctx: Ctx, rule_id: str, kind: str) -> list[Finding]:
    p = ctx.rule(rule_id)
    start, end = ctx.window(p["window_min"])
    counts = data.llm_errors(ctx.conn, ctx.app, ctx.env, start, end)
    calls, hits = counts["calls"], counts.get(kind, 0)
    if calls < p["min_calls"] or hits / calls < p["min_share"]:
        return []
    share = hits / calls
    n = t.per_100(share)
    if kind == "rate_limit":
        title = f"{n} of every 100 AI calls are turned away by the AI provider's rate limit"
        why = "Those requests fail or wait to retry, so people wait longer or see errors."
        checks = [
            "Check your plan's limits with the AI provider",
            "Spread calls out, or retry after a short pause",
            "See which model is affected on AI usage",
        ]
        what = "turned away by the rate limit"
    else:
        title = f"{n} of every 100 AI calls run out of time before the AI answers"
        why = "People wait the full time limit and then get no answer."
        checks = [
            "See which model is slow on AI usage",
            "Check the AI provider's status page",
            "Consider a shorter prompt or a faster model",
        ]
        what = "timed out"
    return [
        Finding(
            rule_id=rule_id,
            subject="",
            severity="look",
            title=title,
            why_it_matters=why,
            what_to_check=checks,
            numbers={"share": round(share, 4), "calls": calls, "window_min": p["window_min"]},
            links=[AI_LINK],
            how_decided=(
                f"{hits} of {calls} AI calls over the last {p['window_min']} minutes "
                f"({t.pct(share)}) {what}; the rule flags at least {t.pct(p['min_share'])} "
                f"with at least {p['min_calls']} calls."
            ),
        )
    ]


@rule("LLM-001", requires=6)
def rate_limits(ctx: Ctx) -> list[Finding]:
    return _provider_errors(ctx, "LLM-001", "rate_limit")


@rule("LLM-002", requires=6)
def timeouts(ctx: Ctx) -> list[Finding]:
    return _provider_errors(ctx, "LLM-002", "timeout")


@rule("COST-001", requires=6)
def spend_spike(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("COST-001")
    start, end = ctx.window(p["window_min"])
    usual = ctx.usual(start, end)
    if usual is None:
        return []
    cur, _ = data.minute_sums(ctx.conn, ctx.app, ctx.env, [(start, end)], ["cost_usd"])
    old, days = data.minute_sums(ctx.conn, ctx.app, ctx.env, usual.windows, ["cost_usd"])
    if not days:
        return []
    cost, base = cur["cost_usd"], usual.per_window(old["cost_usd"], days)
    if cost < p["min_factor"] * base or cost - base < p["min_extra_usd"]:
        return []
    per_day = DAY / usual.length
    if base > 0:
        title = f"Your AI spend is {t.times(cost / base)} times higher than usual"
    else:
        title = f"Your AI spend jumped to {t.money(cost)} in the last hour, usually almost nothing"
    return [
        Finding(
            rule_id="COST-001",
            subject="",
            severity="look",
            title=title,
            why_it_matters=(
                f"At this rate the next 24 hours will cost about {t.money(cost * per_day)} "
                f"instead of the usual {t.money(base * per_day)}."
            ),
            what_to_check=[
                "See which prompt version costs the most on AI usage",
                "Check whether prompts got longer after the last change",
                "Open the most expensive requests",
            ],
            numbers={
                "cost_usd": round(cost, 4),
                "usual_cost_usd": round(base, 4),
                "window_min": p["window_min"],
            },
            links=[AI_LINK],
            how_decided=(
                f"AI spend over the last {p['window_min']} minutes ({t.money(cost)}) is at least "
                f"{p['min_factor']} times the usual for this hour ({t.money(base)}) and at least "
                f"{t.money(p['min_extra_usd'])} more. Usual is {usual.words}."
            ),
        )
    ]


@rule("COST-002", requires=6)
def bigger_prompts(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("COST-002")
    start, end = ctx.window(p["window_min"])
    calls, avg = data.input_tokens(ctx.conn, ctx.app, ctx.env, start, end)
    before_calls, before = data.input_tokens(ctx.conn, ctx.app, ctx.env, start - DAY, start)
    if calls < p["min_calls"] or before_calls < p["min_calls"] or before <= 0:
        return []
    if avg < p["min_factor"] * before:
        return []
    grew = (avg / before - 1) * 100
    return [
        Finding(
            rule_id="COST-002",
            subject="",
            severity="fyi",
            title=(
                f"Prompts got {grew:.0f}% longer: the AI now reads about {avg:,.0f} tokens per "
                f"call, up from {before:,.0f}"
            ),
            why_it_matters=(
                "Tokens are the words the AI reads and writes. You pay for each one, and longer "
                "prompts are slower."
            ),
            what_to_check=[
                "Check what changed in the prompt or in the documents you send with it",
                "Compare prompt versions on AI usage",
            ],
            numbers={"input_tokens": round(avg), "usual_input_tokens": round(before)},
            links=[AI_LINK],
            how_decided=(
                f"The average words the AI read per call (tokens) over the last "
                f"{p['window_min']} minutes ({avg:,.0f}, {calls} calls) is at least "
                f"{p['min_factor']} times the previous 24 hours ({before:,.0f}, "
                f"{before_calls} calls)."
            ),
        )
    ]
