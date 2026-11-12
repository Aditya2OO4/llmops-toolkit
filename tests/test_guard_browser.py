"""G1: the browser beacon (interaction events, beacon key, guard.js) and GUARD-006..008."""

from __future__ import annotations

from pathlib import Path

import pytest

from llmops_server import beacon
from llmops_server.insights import config
from tests.conftest import AUTH
from tests.insights_helpers import APP, ENV, NOW, run_rule
from tests.test_guard import ignore

GUARD_JS = Path(__file__).resolve().parent.parent / "llmops_server" / "guard" / "guard.js"
BOT, HUMAN, TEAM = "c_aaaaaaaaaaaa", "c_bbbbbbbbbbbb", "c_cccccccccccc"


def tap(client_id=BOT, **kw) -> dict:
    ev = {
        "type": "interaction",
        "service": APP,
        "env": ENV,
        "ts": NOW - 60,
        "client": client_id,
        "page": "/search",
        "input_mode": "mouse",
        "clicks": 20,
        "click_gap_ms_p10": 60,
        "click_gap_ms_median": 90,
    }
    return ev | kw


def send(client, events: list[dict]) -> None:
    r = client.post("/v1/ingest", json=events, headers=AUTH)
    assert r.status_code == 202 and r.json()["rejected"] == 0, r.text
    assert client.app.state.writer.flush()


def key(client) -> str:
    client.app.state.known_apps.add(["shop", APP])  # these apps sent events with the API key
    return beacon.public_key(client.app.state.settings)


# The beacon endpoint


def test_beacon_key_is_its_own_setting_and_not_the_api_key(client):
    k = key(client)
    assert k == client.app.state.settings.beacon_key and k != client.app.state.settings.api_key
    assert beacon.key_ok(k, k) and not beacon.key_ok("x" * 24, k)
    assert not beacon.key_ok(None, k) and not beacon.key_ok(k, "")


def test_browser_can_post_interactions_with_the_beacon_key_as_text_plain(client):
    body = (
        '[{"type":"interaction","service":"shop","env":"test","ts":1,'
        '"page":"/a","input_mode":"touch"}]'
    )
    r = client.post(
        f"/v1/ingest?key={key(client)}", content=body, headers={"content-type": "text/plain"}
    )
    assert r.status_code == 202 and r.json()["accepted"] == 1
    assert client.app.state.writer.flush()
    from sqlalchemy import select

    from llmops_server.models_ui import interactions

    with client.app.state.engine.connect() as conn:
        (row,) = conn.execute(select(interactions)).all()
    assert row.client.startswith("c_") and row.page == "/a" and row.input_mode == "touch"


def test_the_server_sets_the_visitor_id_not_the_page(client):
    ev = tap(client_id="c_deadbeefdead")
    r = client.post(f"/v1/ingest?key={key(client)}", json=[ev])
    assert r.status_code == 202
    assert client.app.state.writer.flush()
    from sqlalchemy import select

    from llmops_server.models_ui import interactions

    with client.app.state.engine.connect() as conn:
        (row,) = conn.execute(select(interactions)).all()
    assert row.client != "c_deadbeefdead"  # a page cannot pick whose behavior it reports


def test_beacon_key_only_allows_interaction_events(client):
    span = {"type": "queue", "service": "s", "env": "e", "ts": 1, "queue": "q", "depth": 1}
    r = client.post(f"/v1/ingest?key={key(client)}", json=[span, tap()])
    assert r.status_code == 202 and r.json()["accepted"] == 1 and r.json()["rejected"] == 1
    assert "interaction" in r.json()["errors"][0]["reason"]


def test_wrong_or_missing_key_is_rejected(client):
    assert client.post("/v1/ingest?key=nope", json=[tap()]).status_code == 401
    assert client.post("/v1/ingest", json=[tap()]).status_code == 401


def test_beacon_requests_are_small_and_rate_limited(client):
    url = f"/v1/ingest?key={key(client)}"
    assert client.post(url, json=[tap()] * 11).status_code == 413
    assert client.post(url, content=b"[" + b" " * 20_000 + b"]").status_code == 413
    limiter = beacon.Limiter()
    assert all(limiter.allow("c_x", 1, now=0) for _ in range(beacon.MAX_PER_MINUTE))
    assert not limiter.allow("c_x", 1, now=0) and limiter.allow("c_x", 1, now=60)


def test_bad_numbers_are_rejected_one_by_one(client):
    r = client.post(
        "/v1/ingest", json=[tap(clicks=-1), tap(click_gap_ms_p10=1e12), tap()], headers=AUTH
    )
    assert r.json()["accepted"] == 1 and r.json()["rejected"] == 2


def test_guard_js_is_served_and_under_5_kb(client):
    r = client.get("/guard.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert r.text == GUARD_JS.read_text(encoding="utf-8")
    # read_text gives LF bytes: a Windows checkout has CRLF (+1 byte a line), CI and the wheel LF
    assert len(GUARD_JS.read_text(encoding="utf-8").encode("utf-8")) < 5 * 1024


# GUARD-006 click speed


def test_g006_fires_for_fast_clicks_among_normal_visitors(client):
    send(client, [tap(), tap(HUMAN, click_gap_ms_p10=450, click_gap_ms_median=700)])
    (f,) = run_rule(client, "GUARD-006")
    assert (f.severity, f.subject) == ("look", BOT) and f.numbers["click_gap_ms_p10"] == 60
    assert "0.06 s" in f.how_decided and "cannot tell" in f.how_decided


def test_g006_humans_we_must_not_flag(client):
    send(
        client,
        [
            tap(TEAM, input_mode="keyboard_only", click_gap_ms_p10=30),  # keyboard-only user
            tap(HUMAN, clicks=5),  # below the minimum number of clicks
            tap("c_dddddddddddd", click_gap_ms_p10=121),  # fast but a person
            tap("c_eeeeeeeeeeee", clicks=0, click_gap_ms_p10=None, click_gap_ms_median=None),
        ],
    )
    assert run_rule(client, "GUARD-006") == []


def test_g006_a_page_where_everyone_clicks_fast_is_normal(client):
    clickers = [tap(f"c_{i:012x}", page="/game") for i in range(4)]
    send(client, [*clickers, tap(BOT, page="/search")])  # only /search is out of the ordinary
    assert [f.subject for f in run_rule(client, "GUARD-006")] == [BOT]


def test_g006_compares_like_with_like_input_mode(client):
    send(client, [tap(f"c_{i:012x}", input_mode="touch") for i in range(3)] + [tap(BOT)])
    assert [f.subject for f in run_rule(client, "GUARD-006")] == [
        BOT
    ]  # mouse is not "normal" for touch


def test_g006_ignored_visitor_is_left_alone(client):
    send(client, [tap()])
    ignore(client, BOT)
    assert run_rule(client, "GUARD-006") == []


# GUARD-007 page speed


def test_g007_fires_for_many_pages_with_tiny_gaps(client):
    send(client, [tap(pages_per_min=52, nav_gap_ms_min=150, clicks=0, click_gap_ms_p10=None)])
    (f,) = run_rule(client, "GUARD-007")
    assert f.numbers["pages_per_min"] == 52 and "52 pages in a minute" in f.how_decided


def test_g007_quiet_for_a_busy_reader_or_a_few_fast_pages(client):
    send(
        client,
        [
            tap(HUMAN, pages_per_min=40, nav_gap_ms_min=900),  # many pages but each is read
            tap(TEAM, pages_per_min=3, nav_gap_ms_min=100),  # a redirect or two
            tap(BOT, pages_per_min=45, nav_gap_ms_min=None),
        ],
    )
    assert run_rule(client, "GUARD-007") == []


# GUARD-008 form speed


def form(**kw) -> dict:
    return tap(form_fill_ms=300, form_fields=8, clicks=0, click_gap_ms_p10=None) | kw


def test_g008_fires_for_an_instant_form(client):
    send(client, [form()])
    (f,) = run_rule(client, "GUARD-008")
    assert (f.severity, f.subject) == (
        "fyi",
        f"{BOT}:/search",
    ) and "8 fields of a form" in f.how_decided


def test_g008_autofill_paste_short_and_slow_forms_do_not_fire(client):
    send(
        client,
        [
            form(autofill=True),  # password manager
            form(client_id=HUMAN, form_fields=3),  # a short form
            form(client_id=TEAM, form_fill_ms=9000),  # a person typing
        ],
    )
    assert run_rule(client, "GUARD-008") == []


# Settings


def test_browser_rules_ship_off_and_one_switch_turns_them_on():
    off, on = config.load(), config.load(browser_rules=True)
    for rid in ("GUARD-006", "GUARD-007", "GUARD-008", "GUARD-009"):
        assert not off.enabled(rid) and on.enabled(rid)
    assert off.enabled("GUARD-001") and on.enabled("GUARD-001")


@pytest.mark.parametrize("rid", ["GUARD-006", "GUARD-007", "GUARD-008", "GUARD-009"])
def test_browser_rules_are_silent_without_the_beacon(client, rid):
    assert run_rule(client, rid) == []


# GUARD-009 several weak signals together


def test_g009_fires_for_two_signals_together(client):
    send(client, [tap(untrusted_events=12, pointer_moved_before_click=False, click_gap_ms_p10=400)])
    (f,) = run_rule(client, "GUARD-009")
    assert (f.severity, f.subject, f.numbers["signals"]) == ("look", BOT, 2.0)
    assert "script-made events" in f.how_decided and "no pointer movement" in f.how_decided


def test_g009_one_signal_alone_never_fires(client):
    slow = {"click_gap_ms_p10": 500}
    send(
        client,
        [
            tap(BOT, **slow, untrusted_events=40),  # only script-made events (a browser extension?)
            tap(HUMAN, **slow, pointer_moved_before_click=False),  # only no pointer movement
            tap(TEAM, click_gap_ms_p10=50),  # only fast clicks
        ],
    )
    assert run_rule(client, "GUARD-009") == []


def test_g009_touch_keyboard_and_assistive_tech_are_not_pointerless(client):
    quiet = {"click_gap_ms_p10": 500, "pointer_moved_before_click": False}
    send(
        client,
        [
            tap(BOT, **quiet, input_mode="touch", untrusted_events=3),  # taps have no pointer moves
            tap(HUMAN, **quiet, input_mode="keyboard_only", clicks=0, untrusted_events=5),
        ],
    )
    assert run_rule(client, "GUARD-009") == []


def test_g009_signals_from_different_reports_add_up_for_one_visitor(client):
    send(client, [tap(click_gap_ms_p10=60), tap(untrusted_events=2, click_gap_ms_p10=None)])
    assert [f.subject for f in run_rule(client, "GUARD-009")] == [BOT]


def test_g009_becomes_action_when_it_also_reached_a_private_page(client):
    from tests.test_guard import burst

    send(client, [tap(click_gap_ms_p10=60, untrusted_events=4)])
    send(client, burst(BOT, 2, "/admin/users"))
    (f,) = run_rule(client, "GUARD-009")
    assert f.severity == "action" and "usually private" in f.why_it_matters


def test_g009_ignored_visitor_is_left_alone(client):
    send(client, [tap(click_gap_ms_p10=60, untrusted_events=4)])
    ignore(client, BOT)
    assert run_rule(client, "GUARD-009") == []
