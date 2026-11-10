"""What a message says: the same plain words as the finding, "unusual" never "bot". No raw IPs."""

from __future__ import annotations

from typing import Any

from llmops_server.ui_view import epoch

VERSION = 1
SEVERITY_WORD = {"action": "Needs action", "look": "Worth a look", "fyi": "For your information"}


def link(public_url: str, app: str) -> str:
    return f"{public_url.rstrip('/')}/apps/{app}/attention" if public_url else ""


def item(row: Any) -> dict:
    return {
        "id": row.id,
        "rule_id": row.rule_id,
        "severity": row.severity,
        "title": row.title,
        "why_it_matters": row.why_it_matters,
        "what_to_check": list(row.what_to_check),
        "how_decided": row.how_decided,
        "numbers": dict(row.evidence.get("numbers", {})),
        "first_seen": epoch(row.first_seen),
    }


def payload(app: str, env: str, kind: str, rows: list[Any], public_url: str, now: float) -> dict:
    return {
        "version": VERSION,
        "kind": kind,  # immediate | digest | test
        "app": app,
        "env": env,
        "sent_at": now,
        "link": link(public_url, app),
        "items": [item(r) for r in rows],
    }


def subject(app: str, kind: str, rows: list[Any]) -> str:
    if kind == "test":
        return f"[{app}] Test message from llmops Guard"
    if kind == "digest":
        return f"[{app}] Daily summary: {len(rows)} unusual thing(s) to know about"
    if len(rows) == 1:
        return f"[{app}] {rows[0].title}"
    return f"[{app}] {len(rows)} new things worth a look"


def email_text(app: str, env: str, kind: str, rows: list[Any], public_url: str) -> str:
    if kind == "test":
        return (
            f"This is a test message for {app} ({env}).\n"
            "If you can read it, Guard can reach you. Nothing was blocked and nothing is wrong.\n"
        )
    lines = [f"{app} ({env}). Guard only tells you; it never blocks anyone.", ""]
    for r in rows:
        lines += [f"{SEVERITY_WORD.get(r.severity, r.severity)}: {r.title}", r.why_it_matters]
        lines += [f"  - {step}" for step in r.what_to_check]
        lines += [f"How we decided: {r.how_decided}", ""]
    where = link(public_url, app)
    if where:
        lines.append(f"Open it: {where}")
    return "\n".join(lines) + "\n"
