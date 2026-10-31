"""Guard browser rules GUARD-006..008 (docs/GUARD.md Section 3): click, page and form speed.

They read the timing reports of guard.js and compare like with like (same input mode, same page).
Speed is not proof of anything, so they only ever say "worth a look" or "FYI". Keyboard-only and
assistive-technology visitors, autofill and pasted forms never fire them.
"""

from __future__ import annotations

from llmops_server.guard import data
from llmops_server.insights.model import Ctx, Finding
from llmops_server.insights.rules import rule
from llmops_server.insights.rules.guard import is_sensitive

NOTHING_BLOCKED = "Nothing was blocked."
IGNORE_HINT = "If it is you or a tool you use, choose Ignore this client"
CANNOT_TELL = "We cannot tell if it is a person, a script, or an AI assistant."


def _link(client: str, route: str = "") -> dict:
    query = {"tab": "recent", "client": client}
    if route:
        query["route"] = route
    return {"kind": "requests", "label": "See this visitor's requests", "query": query}


def _rows(ctx: Ctx, minutes: float) -> list[dict]:
    start, end = ctx.window(minutes)
    skip, _ = data.ignored(ctx.conn, ctx.app, ctx.env)
    skip |= set(ctx.cfg.guard.get("allow_clients", []))
    return [
        r
        for r in data.timing_rows(ctx.conn, ctx.app, ctx.env, start, end)
        if r["client"] not in skip
    ]


@rule("GUARD-006", requires=0)
def click_speed(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-006")
    rows = _rows(ctx, p["window_min"])
    active = [
        r for r in rows if r["clicks"] >= p["min_clicks"] and r["click_gap_ms_p10"] is not None
    ]
    active = [r for r in active if r["input_mode"] != "keyboard_only"]
    fast = [r for r in active if r["click_gap_ms_p10"] < p["max_p10_ms"]]
    # Like with like: where most visitors click this fast (a game, a counter) it is normal.
    normal: set[tuple[str, str]] = set()
    for page, mode in {(r["page"], r["input_mode"]) for r in fast}:
        same = {r["client"] for r in active if (r["page"], r["input_mode"]) == (page, mode)}
        quick = {r["client"] for r in fast if (r["page"], r["input_mode"]) == (page, mode)}
        if len(same) >= p["normal_min_visitors"] and len(quick) / len(same) >= p["normal_share"]:
            normal.add((page, mode))
    best: dict[str, dict] = {}
    for r in fast:
        if (r["page"], r["input_mode"]) in normal:
            continue
        if r["client"] not in best or r["click_gap_ms_p10"] < best[r["client"]]["click_gap_ms_p10"]:
            best[r["client"]] = r
    return [
        _click_finding(r, p) for r in sorted(best.values(), key=lambda r: r["click_gap_ms_p10"])[:5]
    ]


def _click_finding(r: dict, p: dict) -> Finding:
    p10, median = r["click_gap_ms_p10"], r["click_gap_ms_median"] or r["click_gap_ms_p10"]
    return Finding(
        rule_id="GUARD-006",
        subject=r["client"],
        severity="look",
        title="One visitor is clicking much faster than people usually do",
        why_it_matters=f"It may be a script or an automated assistant. {NOTHING_BLOCKED}",
        what_to_check=["See what this visitor opened", IGNORE_HINT],
        numbers={
            "clicks": float(r["clicks"]),
            "click_gap_ms_p10": p10,
            "click_gap_ms_median": median,
            "min_clicks": float(p["min_clicks"]),
        },
        links=[_link(r["client"], r["page"])],
        how_decided=(
            f"On {r['page']} this visitor waited about {p10 / 1000:.2f} s between most clicks "
            f"({r['clicks']} clicks, {r['input_mode']} input); people usually wait "
            f"{p['max_p10_ms'] / 1000:.1f} s or more. We flag at least {p['min_clicks']} clicks. "
            f"{CANNOT_TELL}"
        ),
    )


@rule("GUARD-007", requires=0)
def page_speed(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-007")
    best: dict[str, dict] = {}
    for r in _rows(ctx, p["window_min"]):
        gap = r["nav_gap_ms_min"]
        if gap is None or gap >= p["max_nav_gap_ms"] or r["pages_per_min"] < p["min_pages_per_min"]:
            continue
        if r["client"] not in best or r["pages_per_min"] > best[r["client"]]["pages_per_min"]:
            best[r["client"]] = r
    return [
        _page_finding(r, p) for r in sorted(best.values(), key=lambda r: -r["pages_per_min"])[:5]
    ]


def _page_finding(r: dict, p: dict) -> Finding:
    return Finding(
        rule_id="GUARD-007",
        subject=r["client"],
        severity="look",
        title="One visitor is opening pages faster than a person can read them",
        why_it_matters=f"It may be a script or an automated assistant. {NOTHING_BLOCKED}",
        what_to_check=["See what this visitor opened", IGNORE_HINT],
        numbers={
            "pages_per_min": float(r["pages_per_min"]),
            "nav_gap_ms_min": r["nav_gap_ms_min"],
            "min_pages_per_min": float(p["min_pages_per_min"]),
        },
        links=[_link(r["client"])],
        how_decided=(
            f"This visitor opened {r['pages_per_min']} pages in a minute and the shortest wait "
            f"between two pages was {r['nav_gap_ms_min'] / 1000:.2f} s. We flag at least "
            f"{p['min_pages_per_min']} pages a minute with waits under "
            f"{p['max_nav_gap_ms'] / 1000:.1f} s. {CANNOT_TELL}"
        ),
    )


@rule("GUARD-008", requires=0)
def form_speed(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-008")
    best: dict[tuple[str, str], dict] = {}
    for r in _rows(ctx, p["window_min"]):
        fill = r["form_fill_ms"]
        if fill is None or fill >= p["max_fill_ms"] or r["form_fields"] < p["min_fields"]:
            continue
        if r["autofill"]:  # a password manager or paste: fast and legitimate
            continue
        best.setdefault((r["client"], r["page"]), r)
    return [_form_finding(r, p) for r in list(best.values())[:5]]


def _form_finding(r: dict, p: dict) -> Finding:
    return Finding(
        rule_id="GUARD-008",
        subject=f"{r['client']}:{r['page']}",
        severity="fyi",
        title=f"A form on {r['page']} was filled in almost instantly",
        why_it_matters=f"It may be a script or an automated assistant. {NOTHING_BLOCKED}",
        what_to_check=["See what this visitor opened", IGNORE_HINT],
        numbers={"form_fill_ms": r["form_fill_ms"], "form_fields": float(r["form_fields"])},
        links=[_link(r["client"], r["page"])],
        how_decided=(
            f"{r['form_fields']} fields of a form were filled in and sent in "
            f"{r['form_fill_ms'] / 1000:.2f} s, with no sign of autofill or pasting. "
            f"People usually need more than {p['max_fill_ms'] / 1000:.1f} s. "
            f"We flag at least {p['min_fields']} fields. {CANNOT_TELL}"
        ),
    )


def signals(rows: list[dict], c6: dict, c7: dict, c8: dict, c9: dict) -> dict[str, str]:
    """Weak signals in one visitor's reports: name -> plain words. Each has innocent causes."""
    found: dict[str, str] = {}
    for r in rows:
        mode, clicks, p10 = r["input_mode"], r["clicks"], r["click_gap_ms_p10"]
        if mode != "keyboard_only" and clicks >= c6["min_clicks"] and p10 is not None:
            if p10 < c6["max_p10_ms"]:
                found["fast clicks"] = f"clicks about {p10 / 1000:.2f} s apart"
        gap = r["nav_gap_ms_min"]
        if (
            gap is not None
            and gap < c7["max_nav_gap_ms"]
            and r["pages_per_min"] >= c7["min_pages_per_min"]
        ):
            found["fast pages"] = f"{r['pages_per_min']} pages in a minute"
        fill = r["form_fill_ms"]
        if fill is not None and fill < c8["max_fill_ms"] and r["form_fields"] >= c8["min_fields"]:
            if not r["autofill"]:
                found["instant form"] = (
                    f"a {r['form_fields']}-field form sent in {fill / 1000:.2f} s"
                )
        if r["untrusted_events"] > 0:
            found["script-made events"] = f"{r['untrusted_events']} events made by a script"
        # Only a mouse can be "pointerless": touch has no pointer, keyboard-only no clicks.
        if (
            mode == "mouse"
            and clicks >= c9["min_unpointered_clicks"]
            and not r["pointer_moved_before_click"]
        ):
            found["no pointer movement"] = f"{clicks} clicks without the pointer moving first"
    return found


@rule("GUARD-009", requires=0)
def several_signals(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("GUARD-009")
    by_client: dict[str, list[dict]] = {}
    for r in _rows(ctx, p["window_min"]):
        by_client.setdefault(r["client"], []).append(r)
    start, end = ctx.window(p["window_min"])
    sensitive = ctx.cfg.guard.get("sensitive_routes", [])
    hits = data.route_hits(ctx.conn, ctx.app, ctx.env, start, end, ("2xx", "3xx"))
    private = {c for (c, route) in hits if is_sensitive(route, sensitive)}
    out = []
    for client, rows in by_client.items():
        found = signals(
            rows, ctx.rule("GUARD-006"), ctx.rule("GUARD-007"), ctx.rule("GUARD-008"), p
        )
        if len(found) >= p["min_signals"]:
            out.append(_combined(client, found, p, client in private))
    return sorted(out, key=lambda f: -f.numbers["signals"])[:5]


def _combined(client: str, found: dict[str, str], p: dict, private: bool) -> Finding:
    action = "action" if private else "look"
    extra = " It also opened a page that is usually private." if private else ""
    return Finding(
        rule_id="GUARD-009",
        subject=client,
        severity=action,
        title="One visitor is moving much faster than people usually do",
        why_it_matters=f"It may be a script or an automated assistant. {NOTHING_BLOCKED}{extra}",
        what_to_check=[
            "See what this visitor opened",
            IGNORE_HINT,
            "If it reached a private page, check who should have access",
        ],
        numbers={"signals": float(len(found))},
        links=[_link(client)],
        how_decided=(
            f"{len(found)} signs together in {p['window_min']} minutes: "
            + "; ".join(f"{name} ({what})" for name, what in found.items())
            + f". We flag at least {p['min_signals']} together, because each one alone is common "
            f"in normal use. {CANNOT_TELL}"
        ),
    )
