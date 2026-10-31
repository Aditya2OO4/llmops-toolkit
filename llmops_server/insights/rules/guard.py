"""Guard rules GUARD-001..005 (docs/GUARD.md Section 3). Notify only: they never block anything.

Wording is "unusual" / "may be a script", never "bot", unless the client declares itself.
Humans we must not flag are handled by what the rules ignore: visitors on the ignore list, the
`allow_clients` list, small amounts of traffic, and a visitor's own usual rate.
"""

from __future__ import annotations

from statistics import median

from llmops_server.guard import data, patterns
from llmops_server.guard.config import declared_agents
from llmops_server.insights.model import DAY, Ctx, Finding
from llmops_server.insights.rules import rule

NOTHING_BLOCKED = "Nothing was blocked."
LABELS = {"secret": "a secret key or password", "personal data": "personal data"}
IGNORE_HINT = "If it is you or a tool you use, choose Ignore this client"


def _link(label: str, client: str, route: str = "") -> dict:
    query = {"tab": "recent", "client": client}
    if route:
        query["route"] = route
    return {"kind": "requests", "label": label, "query": query}


def _skip(ctx: Ctx) -> tuple[set[str], set[tuple[str, str]]]:
    """Clients to leave alone (ignored or allowed) and (client, route) pairs marked expected."""
    whole, pairs = data.ignored(ctx.conn, ctx.app, ctx.env)
    return whole | set(ctx.cfg.guard.get("allow_clients", [])), pairs


def is_sensitive(route: str, sensitive: list[str]) -> bool:
    low = route.lower()
    return any(low == s.lower() or low.startswith(s.lower().rstrip("/") + "/") for s in sensitive)


@rule("GUARD-001", requires=0)
def request_spike(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-001")
    start, end = ctx.window(p["window_min"])
    now = data.per_client(ctx.conn, ctx.app, ctx.env, start, end)
    if not now:
        return []
    h_end = start - p["history_gap_min"] * 60
    history = data.per_client(ctx.conn, ctx.app, ctx.env, h_end - p["history_days"] * DAY, h_end)
    skip, _ = _skip(ctx)
    rates = {c: v["requests"] / p["window_min"] for c, v in now.items()}
    found: list[tuple[float, Finding]] = []
    for client, v in now.items():
        if client in skip or v["requests"] < p["min_requests"]:
            continue
        rate = rates[client]
        past = history.get(client)
        if past:
            usual, factor = max(past["requests"] / past["minutes"], 1.0), p["min_factor"]
            basis = "that visitor's own usual rate"
        else:
            peers = [r for c, r in rates.items() if c != client]
            usual, factor = max(median(peers) if peers else 0.0, 1.0), p["min_factor_new"]
            basis = "the usual visitor's rate"
        if rate / usual < factor:
            continue
        found.append((v["requests"], _spike(client, v["requests"], rate, usual, basis, p)))
    return [f for _, f in sorted(found, key=lambda x: -x[0])[:5]]


def _spike(client: str, n: float, rate: float, usual: float, basis: str, p: dict) -> Finding:
    return Finding(
        rule_id="GUARD-001",
        subject=client,
        severity="look",
        title="One visitor is sending many more requests than usual",
        why_it_matters=f"It may be a script or an automated assistant. {NOTHING_BLOCKED}",
        what_to_check=[
            "See what this visitor opened",
            f"{IGNORE_HINT}",
            "If it reached a private page, check who should have access",
        ],
        numbers={
            "requests": n,
            "window_min": p["window_min"],
            "per_minute": round(rate, 1),
            "usual_per_minute": round(usual, 1),
        },
        links=[_link("See this visitor's requests", client)],
        how_decided=(
            f"This visitor sent {n:.0f} requests in {p['window_min']} minutes, about {rate:.1f} a "
            f"minute. Compared with {basis} ({usual:.1f} a minute) that is {rate / usual:.0f} "
            f"times more. We flag at least {p['min_requests']} requests. We cannot tell if it is "
            "a person, a script, or an AI assistant."
        ),
    )


@rule("GUARD-002", requires=0)
def sensitive_route(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-002")
    start, end = ctx.window(p["window_min"])
    ok = ("2xx", "3xx")
    hits = data.route_hits(ctx.conn, ctx.app, ctx.env, start, end, ok)
    sensitive = ctx.cfg.guard.get("sensitive_routes", [])
    hits = {k: v for k, v in hits.items() if is_sensitive(k[1], sensitive)}
    if not hits:
        return []
    before = data.route_hits(ctx.conn, ctx.app, ctx.env, start - p["history_days"] * DAY, start, ok)
    skip, expected = _skip(ctx)
    out = []
    for (client, route), (n, _ua) in sorted(hits.items()):
        if client in skip or (client, route) in expected or (client, route) in before:
            continue
        out.append(_private_page(client, route, n, p))
    return out[:10]


def _private_page(client: str, route: str, n: float, p: dict) -> Finding:
    return Finding(
        rule_id="GUARD-002",
        subject=f"{client}:{route}",
        severity="action",
        title=f"A visitor reached {route}, a page that is usually private",
        why_it_matters=(
            f"If this was not you or your team, private data may have been seen. {NOTHING_BLOCKED}"
        ),
        what_to_check=[
            f"Check who should have access to {route}",
            "See what this visitor opened",
            f"{IGNORE_HINT}, or Mark as expected if this page is meant to be open",
        ],
        numbers={"requests": n, "window_min": p["window_min"]},
        links=[_link("See this visitor's requests", client, route)],
        how_decided=(
            f"{route} answered this visitor successfully {n:.0f} times in the last "
            f"{p['window_min']} minutes. We did not see this visitor there in the previous "
            f"{p['history_days']} days and {route} is on your list of private pages."
        ),
    )


@rule("GUARD-003", requires=0)
def declared_clients(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-003")
    agents = declared_agents()
    end = ctx.window(1)[1]
    totals = data.ua_totals(
        ctx.conn, ctx.app, ctx.env, end - p["window_h"] * 3600, end, list(agents)
    )
    skip, _ = _skip(ctx)
    out = []
    for family, by_client in sorted(totals.items()):
        by_client = {c: n for c, n in by_client.items() if c not in skip}
        total = sum(by_client.values())
        if total < p["min_requests"]:
            continue
        top = max(by_client, key=by_client.get)
        out.append(
            Finding(
                rule_id="GUARD-003",
                subject=family,
                severity="fyi",
                title=f"{family} visited {total:.0f} times in the last {p['window_h']} hours",
                why_it_matters=(
                    f"It says it is {agents[family]}. Some apps welcome that, others do not. "
                    f"{NOTHING_BLOCKED}"
                ),
                what_to_check=[
                    "See which pages it opened",
                    f"{IGNORE_HINT}, if you are happy with it visiting",
                ],
                numbers={
                    "requests": total,
                    "visitors": float(len(by_client)),
                    "window_h": p["window_h"],
                },
                links=[_link("See this visitor's requests", top)],
                how_decided=(
                    f"Its user-agent says '{family}' ({agents[family]}). It sent {total:.0f} "
                    f"requests in the last {p['window_h']} hours. We take a client's word for who "
                    "it is; we did not verify it."
                ),
            )
        )
    return out


def _spans(ctx: Ctx, p: dict) -> list[dict]:
    start, end = ctx.window(p["window_min"])
    return data.llm_spans(ctx.conn, ctx.app, ctx.env, start, end, p["max_spans"])


@rule("GUARD-004", requires=6)
def injection_worked(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-004")
    spans = _spans(ctx, p)
    hits = 0
    for s in spans:
        prompt, reply = str(s.get("llm.prompt", "")), str(s.get("llm.response", ""))
        if not prompt or not patterns.has_any(prompt, p["phrases"]):
            continue
        echoed = patterns.has_any(reply, p["echo_markers"])
        refused = patterns.has_any(reply, p["refusal_markers"])
        hits += 1 if echoed or not refused else 0
    if not hits:
        return []
    return [
        Finding(
            rule_id="GUARD-004",
            subject="injection",
            severity="action",
            title="Someone asked the AI to ignore its instructions, and it may have done so",
            why_it_matters="The AI may have shown its hidden instructions or gone off its task.",
            what_to_check=[
                "Open the AI usage page and read the answers around this time",
                "Add a check that the AI refuses to share its instructions",
            ],
            numbers={
                "answers": float(hits),
                "checked": float(len(spans)),
                "window_min": p["window_min"],
            },
            links=[{"kind": "ai", "label": "Open AI usage", "query": {}}],
            how_decided=(
                f"{hits} of {len(spans)} recent AI calls had a message like 'ignore previous "
                "instructions' and the answer either repeated the AI's own instructions or did "
                "not refuse. This is a text match, so it can be wrong."
            ),
        )
    ]


@rule("GUARD-005", requires=6)
def sensitive_output(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-005")
    spans = _spans(ctx, p)
    kinds: dict[str, list[str]] = {"secret": [], "personal data": []}
    for s in spans:
        reply = str(s.get("llm.response", ""))
        kinds["secret"] += patterns.secrets(reply, p["min_entropy"])
        kinds["personal data"] += patterns.personal_data(reply)
    out = []
    for kind, found in kinds.items():
        if not found:
            continue
        out.append(
            Finding(
                rule_id="GUARD-005",
                subject=kind,
                severity="action",
                title=f"AI answers contain what looks like {LABELS[kind]}",
                why_it_matters="Anyone who reads these answers can see it. Keep it from the AI.",
                what_to_check=[
                    "Open the AI usage page and find the answer",
                    "Remove the value from the prompt, documents or tools the AI can read",
                ],
                numbers={"matches": float(len(found)), "checked": float(len(spans))},
                links=[{"kind": "ai", "label": "Open AI usage", "query": {}}],
                how_decided=(
                    f"{len(found)} {kind} patterns were found in {len(spans)} recent answers, for "
                    f"example {patterns.mask(found[0])}. Only the first 4 characters are shown "
                    "and stored. This is a pattern match, so it can be wrong."
                ),
            )
        )
    return out
