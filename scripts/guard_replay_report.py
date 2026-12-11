# ruff: noqa: E501  (report text and docstring lines are prose)
"""Guard G2: feed the replay corpus to the real rules and report measured false-positive and miss rates.

    python scripts/guard_replay_report.py ui/e2e-guard/out/corpus.json [--write docs/guard-replay-report.md]

The corpus (ui/e2e-guard) holds the reports a real Chromium sent while scripted and human-like sessions
ran against the real guard.js. Each session is judged alone, as one visitor among a fixed background of
ordinary visitors, by GUARD-006..009 with the thresholds in guard.yaml. Prints a markdown report (also to the
GitHub job summary) and exits 1 when the gate in GATES fails.

The "humans" are simulations of people (real browser events, simulated time), not people. A rate measured here is
a floor for the false-positive rate on real traffic, not a promise about it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import delete

from llmops_server.api_ui import queries as q
from llmops_server.config import ServerSettings
from llmops_server.insights.config import load
from llmops_server.insights.model import Ctx
from llmops_server.insights.rules import RULES
from llmops_server.main import create_app
from llmops_server.models_ui import interactions

NOW = 1_760_101_200.0
APP, ENV = "corpus", "ci"
KEY = "replay-key"
RULE_IDS = ("GUARD-006", "GUARD-007", "GUARD-008", "GUARD-009")
BACKGROUND = 12  # ordinary visitors present while each session is judged
# Humans the product promised not to bother (docs/GUARD.md Section 0): must never fire.
PROTECTED = (
    "human-keyboard-only",
    "human-screen-reader",
    "human-autofill",
    "human-password-manager",
    "human-touch",
)
MAX_HUMAN_FP = 0.02  # overall false-positive rate over all human sessions
MUST_CATCH = ("script-fast-clicks", "script-synthetic-clicks", "script-page-crawler")
MIN_CATCH = 0.9


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {KEY}"}


def _events(client_id: str, reports: list[dict]) -> list[dict]:
    return [
        {
            **r,
            "service": APP,
            "env": ENV,
            "ts": NOW - 60,
            "client": client_id,
            "type": "interaction",
        }
        for r in reports
    ]


def _fired(client: TestClient, cfg, client_id: str) -> set[str]:
    fired: set[str] = set()
    with client.app.state.engine.connect() as conn:
        first = q.first_seen(conn, APP, ENV)
        ctx = Ctx(conn=conn, app=APP, env=ENV, now=NOW, first_seen=first, last_seen=None, cfg=cfg)
        for rid in RULE_IDS:
            if any(f.subject.startswith(client_id) for f in RULES[rid].fn(ctx)):
                fired.add(rid)
    return fired


def _post(client: TestClient, events: list[dict]) -> None:
    for i in range(0, len(events), 400):
        r = client.post("/v1/ingest", json=events[i : i + 400], headers=_auth())
        assert r.status_code == 202 and r.json()["rejected"] == 0, r.text
    assert client.app.state.writer.flush()


def evaluate(corpus: dict) -> dict[str, dict]:
    tmp = tempfile.mkdtemp()
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp}/replay.db",
        api_key=KEY,
        retention_interval_s=0,
        insights_interval_s=0,
    )
    cfg = load(browser_rules=True)
    results: dict[str, dict] = {}
    with TestClient(create_app(settings)) as client:
        plain = corpus["profiles"]["human-plain"]["sessions"][:BACKGROUND]
        for i, reports in enumerate(plain):  # the background: ordinary visitors, always present
            _post(client, _events(f"c_{0xB0000 + i:012x}", reports))
        n = 0
        for name, profile in corpus["profiles"].items():
            rows = []
            for reports in profile["sessions"]:
                n += 1
                cid = f"c_{n:012x}"
                _post(client, _events(cid, reports))
                rows.append(_fired(client, cfg, cid))
                with client.app.state.engine.begin() as conn:
                    conn.execute(delete(interactions).where(interactions.c.client == cid))
            results[name] = {"kind": profile["kind"], "about": profile["about"], "fired": rows}
    return results


def _rate(hits: int, n: int) -> str:
    return f"{100 * hits / n:.1f}%" if n else "n/a"


def _upper(hits: int, n: int) -> str:
    """95% upper bound: rule of three when nothing was seen, else a normal approximation."""
    if not n:
        return "n/a"
    p = hits / n
    bound = 3 / n if hits == 0 else min(1.0, p + 1.96 * (p * (1 - p) / n) ** 0.5)
    return f"{100 * bound:.1f}%"


def report(results: dict[str, dict], sessions: int) -> tuple[str, list[str]]:
    failures: list[str] = []
    lines = ["# G2 replay report: measured false-positive and miss rates", ""]
    lines += [
        f"{sessions} sessions per profile, driven through real Chromium against the real `guard.js`; "
        f"each judged alone among {BACKGROUND} ordinary visitors by GUARD-006..009 with the thresholds in "
        "`llmops_server/guard/guard.yaml`. The people are simulations (real browser events, simulated time).",
        "",
        "## Scripted visitors (we want them noticed): miss rate = 1 - noticed",
        "",
        "| Profile | What it does | Sessions | Noticed | Miss rate | 006 | 007 | 008 | 009 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    humans, h_hits, h_n = [], 0, 0
    for name, r in results.items():
        n, fired = len(r["fired"]), r["fired"]
        any_hit = sum(1 for f in fired if f)
        per = [sum(1 for f in fired if rid in f) for rid in RULE_IDS]
        if r["kind"] == "bot":
            cells = " | ".join(_rate(c, n) for c in per)
            lines.append(
                f"| {name} | {r['about']} | {n} | {_rate(any_hit, n)} | {_rate(n - any_hit, n)} | {cells} |"
            )
            if name in MUST_CATCH and n and any_hit / n < MIN_CATCH:
                failures.append(
                    f"{name}: noticed {_rate(any_hit, n)}, needs at least {MIN_CATCH:.0%}"
                )
        else:
            humans.append((name, r, n, any_hit, per))
            h_hits, h_n = h_hits + any_hit, h_n + n
    lines += [
        "",
        "## People (we must not bother them): false-positive rate",
        "",
        "| Profile | What it does | Sessions | Flagged | False-positive rate | 95% upper bound | 006 | 007 | 008 | 009 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, r, n, any_hit, per in humans:
        cells = " | ".join(_rate(c, n) for c in per)
        lines.append(
            f"| {name}{' (protected)' if name in PROTECTED else ''} | {r['about']} | {n} | {any_hit} "
            f"| {_rate(any_hit, n)} | {_upper(any_hit, n)} | {cells} |"
        )
        if name in PROTECTED and any_hit:
            failures.append(
                f"{name}: {any_hit} of {n} flagged; protected people must never be flagged"
            )
    lines += [
        "",
        f"**All people together:** {h_hits} of {h_n} flagged = {_rate(h_hits, h_n)} "
        f"(95% upper bound {_upper(h_hits, h_n)}). Gate: at most {MAX_HUMAN_FP:.0%}.",
    ]
    if h_n and h_hits / h_n > MAX_HUMAN_FP:
        failures.append(f"all people: {_rate(h_hits, h_n)} flagged, limit {MAX_HUMAN_FP:.0%}")
    lines += [
        "",
        "## How to read this",
        "- A miss is not a bug when it is listed as undetectable (`script-humanized`): automation that behaves like a person looks like one.",
        "- Zero false positives here does not mean zero on real traffic: real people are more varied than these profiles.",
        "- The browser rules ship switched off. This report is the evidence for the owner's decision to switch them on.",
        "",
        "## What the replay found and what is still weak",
        "- **Fixed after the first run:** a keyboard-only user tabbing quickly through a form was flagged by GUARD-008, because `guard.js` counted every field in the form. It now counts only fields that received input (`form_fields`), so tabbing through is not filling.",
        "- **Not detectable, by design:** `script-humanized` (delays and mouse paths like a person) and `script-set-values-form` (sets values and fires a plain input event; to the browser that is a password manager). The server-side rules (GUARD-001..005) cover scripts that behave like people but send many requests.",
        "- **Thin margin:** `human-double-clicker` has a 10th-percentile gap of about 130 ms against a 120 ms threshold. Someone who double-clicks faster would be flagged by GUARD-006 alone. 009 needs two signs, so it does not fire for them.",
        "",
        "## Gate",
        "- Protected people (keyboard-only, screen-reader, autofill, password manager, touch) are never flagged.",
        f"- At most {MAX_HUMAN_FP:.0%} of all people are flagged.",
        f"- The plain scripts ({', '.join(MUST_CATCH)}) are noticed at least {MIN_CATCH:.0%} of the time.",
        "",
        "**Result: " + ("FAIL**" if failures else "PASS**"),
    ]
    lines += [f"- {f}" for f in failures]
    return "\n".join(lines) + "\n", failures


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--write", help="also write the report to this file")
    args = ap.parse_args()
    corpus = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    text, failures = report(evaluate(corpus), corpus["sessions_per_profile"])
    print(text)
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8", newline="\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
