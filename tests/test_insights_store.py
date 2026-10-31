"""U3: what happens to findings over time, for every enabled rule (docs/INSIGHTS.md Section 6):
dedupe by fingerprint, auto-resolve after 10 quiet minutes, snooze, severity escalation."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from llmops_server.insights import config, evaluator
from llmops_server.insights.rules import RULES
from llmops_server.models import TABLES
from llmops_server.models_ui import ROLLUPS, insights, logs
from tests.insights_helpers import NOW, evals, every, log, send, task
from tests.test_guard import burst
from tests.test_insights_rules import _with_slow_ai, history, traffic
from tests.test_insights_rules_ai import calls

DAY = 86_400
RECENT = (NOW - 600, NOW)

FIRE = {
    "ERR-001": lambda: history() + traffic(30, failed=6),
    "ERR-002": lambda: [log(NOW - 300 + i, f"payment failed for order {i}") for i in range(3)],
    "SLOW-001": lambda: history("/search", dur=200) + traffic(30, route="/search", dur=3000),
    "SLOW-002": lambda: _with_slow_ai(20, 4000),
    "LLM-001": lambda: calls(18) + calls(2, error="rate_limit"),
    "LLM-002": lambda: calls(19) + calls(1, error="timeout"),
    "COST-001": lambda: (
        calls(120, span=(NOW - 10_800, NOW - 3600), cost=0.005) + calls(20, cost=0.05)
    ),
    "COST-002": lambda: (
        calls(10, span=(NOW - 7200, NOW - 3600), tokens=1000) + calls(10, tokens=1500)
    ),
    "QUAL-001": lambda: (
        evals(NOW - 2 * DAY, "r3", "v3", 0.9, 20) + evals(NOW - DAY, "r4", "v4", 0.8, 20)
    ),
    "QUAL-002": lambda: (
        evals(NOW - 2 * DAY, "o1", "v1", 0.9, 20, mode="online")
        + evals(NOW - 1200, "o2", "v1", 0.75, 20, mode="online")
    ),
    "TASK-001": lambda: [
        task(ts, "failure" if i < 2 else "success") for i, ts in enumerate(every(*RECENT, 20))
    ],
    "SILENT-001": lambda: traffic(10, span=(NOW - 1800, NOW - 1740)),
    "GUARD-001": lambda: burst("c_aaaaaaaaaaaa", 400),
    "GUARD-002": lambda: burst("c_aaaaaaaaaaaa", 2, "/admin"),
    "GUARD-003": lambda: burst("c_aaaaaaaaaaaa", 5, ua="GPTBot"),
}
ENABLED = sorted(r for r in RULES if config.load().enabled(r))


def rows(client, rule_id: str | None = None):
    stmt = select(insights)
    if rule_id:
        stmt = stmt.where(insights.c.rule_id == rule_id)
    with client.app.state.engine.connect() as conn:
        return list(conn.execute(stmt))


def run(client, now: float = NOW, cfg=None) -> None:
    evaluator.evaluate(client.app.state.engine, cfg or config.load(), now)


def wipe_data(client) -> None:
    """Every raw and rollup row gone: no rule can match any more."""
    with client.app.state.engine.begin() as conn:
        for table in [
            *(m.__table__ for m in TABLES.values()),
            logs,
            *(t for t, _ in ROLLUPS.values()),
        ]:
            conn.execute(delete(table))


def test_every_enabled_rule_is_covered():
    assert set(FIRE) == set(ENABLED)
    assert not config.load().enabled("TASK-002") and not config.load().enabled("SETUP-001")


@pytest.mark.parametrize("rule_id", ENABLED)
def test_same_problem_is_one_item_that_updates(client, rule_id):
    send(client, FIRE[rule_id]())
    run(client)
    run(client, NOW + 60)
    (row,) = rows(client, rule_id)
    assert row.status == "open" and row.id.startswith("ins_")
    assert client.get("/api/v1/apps/shop/insights?env=test").json()["items"]


@pytest.mark.parametrize("rule_id", ENABLED)
def test_resolves_after_10_quiet_minutes_and_recurs_as_new(client, rule_id):
    send(client, FIRE[rule_id]())
    run(client)
    wipe_data(client)
    run(client, NOW + 540)
    assert rows(client, rule_id)[0].status == "open"  # 9 minutes: not yet
    run(client, NOW + 600)
    (row,) = rows(client, rule_id)
    assert row.status == "resolved"
    client.app.state.clock = lambda: NOW + 600
    resolved = client.get("/api/v1/apps/shop/insights?env=test&status=resolved").json()["items"]
    (item,) = [i for i in resolved if i["rule_id"] == rule_id]
    assert item["id"] == row.id and item["last_seen"] == NOW + 600  # when it was resolved
    send(client, FIRE[rule_id]())
    run(client)  # same problem again: a new item, the resolved one stays in history
    assert sorted(r.status for r in rows(client, rule_id)) == ["open", "resolved"]


@pytest.mark.parametrize("rule_id", ENABLED)
def test_snooze_hides_for_24_hours_but_keeps_evaluating(client, rule_id):
    client.app.state.clock = lambda: NOW
    send(client, FIRE[rule_id]())
    run(client)
    (row,) = rows(client, rule_id)
    resp = client.post(f"/api/v1/apps/shop/insights/{row.id}/snooze")
    assert resp.status_code == 200 and resp.json()["snoozed_until"] == NOW + DAY
    summary = client.get("/api/v1/apps/shop/summary?env=test").json()
    assert row.id not in [i["id"] for i in summary["insights"]]
    listed = client.get("/api/v1/apps/shop/insights?env=test").json()["items"]
    assert listed[-1]["id"] == row.id  # still listed, after the not-snoozed ones
    run(client, NOW + 60)
    (again,) = rows(client, rule_id)
    assert again.snoozed_until is not None and again.last_seen > row.last_seen


def test_snoozed_item_reappears_when_it_gets_worse(client):
    client.app.state.clock = lambda: NOW
    send(client, history() + traffic(40, failed=2))  # 5%: worth a look
    run(client)
    (row,) = rows(client, "ERR-001")
    assert row.severity == "look"
    client.post(f"/api/v1/apps/shop/insights/{row.id}/snooze")
    send(client, traffic(20, failed=20))  # now 22 of 60 fail: needs action, critical
    run(client, NOW + 60)
    (row,) = rows(client, "ERR-001")
    assert (row.severity, row.critical, row.snoozed_until) == ("action", True, None)
    assert client.get("/api/v1/apps/shop/summary?env=test").json()["verdict"]["level"] == "critical"


def test_snooze_errors(client):
    assert client.post("/api/v1/apps/shop/insights/ins_nope/snooze").status_code == 404
    send(client, FIRE["SILENT-001"]())
    run(client)
    (row,) = rows(client)
    body = client.post(f"/api/v1/apps/other/insights/{row.id}/snooze").json()
    assert body["error"]["code"] == "not_found"


def test_disabled_rule_resolves_its_items(client, tmp_path):
    send(client, FIRE["SILENT-001"]())
    run(client)
    override = tmp_path / "insights.yaml"
    override.write_text("rules:\n  SILENT-001:\n    enabled: false\n", encoding="utf-8")
    run(client, NOW + 60, cfg=config.load(str(override)))
    assert rows(client)[0].status == "resolved"


def test_a_broken_rule_neither_stops_others_nor_resolves(client, monkeypatch):
    send(client, FIRE["ERR-001"]() + FIRE["LLM-001"]())
    run(client)
    assert {r.rule_id for r in rows(client)} == {"ERR-001", "LLM-001"}

    def boom(ctx):
        raise RuntimeError("bad rule")

    monkeypatch.setitem(RULES, "ERR-001", RULES["ERR-001"].__class__("ERR-001", 4, boom))
    wipe_data(client)
    run(client, NOW + 900)
    status = {r.rule_id: r.status for r in rows(client)}
    assert status == {"ERR-001": "open", "LLM-001": "resolved"}


def test_resolve_after_can_be_shortened():
    assert config.load(resolve_after_s=30).resolve_after_s == 30
    assert config.load().resolve_after_s == 600 and config.load().snooze_s == DAY
