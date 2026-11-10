"""G3: Guard notifications. Defaults off, once per finding, digest for fyi, quiet hours, webhook
signature, email, retries, settings never leak secrets. Time is passed in, nothing sleeps."""

from __future__ import annotations

import hashlib
import hmac
import json
import smtplib

import httpx
import pytest

from llmops_server.insights import store as insights_store
from llmops_server.insights.config import load
from llmops_server.insights.model import Finding
from llmops_server.notify import channels, job
from llmops_server.notify.store import Settings
from tests.insights_helpers import APP, ENV, NOW

URL = "https://hooks.example.test/abc1234"
PATH = f"/api/v1/apps/{APP}/alerts"
Q = {"env": ENV}


def finding(rule="GUARD-009", severity="look", subject="c_aaaaaaaaaaaa", title="Unusual visitor"):
    return Finding(
        rule_id=rule,
        subject=subject,
        severity=severity,
        title=title,
        why_it_matters="Nothing was blocked.",
        what_to_check=["See what this visitor opened"],
        numbers={"clicks": 41.0},
        how_decided="Two signals together.",
    )


class Hook:
    """A fake receiver: remembers every request, answers with `status`."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return httpx.Response(self.status)

    def bodies(self) -> list[dict]:
        return [json.loads(c.content) for c in self.calls]


@pytest.fixture
def hook(client):
    h = Hook()
    client.app.state.settings.notify_allow_private = True  # the fake host does not resolve
    client.app.state.clock = lambda: NOW
    client.app.state.notify_client = httpx.Client(transport=httpx.MockTransport(h))
    return h


def add(client, *findings, at=NOW):
    with client.app.state.engine.begin() as conn:
        insights_store.apply(conn, APP, ENV, findings, at, load())


def turn_on(client, **over):
    body = {"enabled": True, "webhook_url": URL, "webhook_secret": "s3cret"} | over
    r = client.put(PATH, params=Q, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def tick(client, now=NOW) -> int:
    app = client.app
    return job.run_once(app.state.engine, app.state.settings, now, app.state.notify_client)


# defaults and settings


def test_everything_is_off_by_default_and_nothing_is_sent(client, hook):
    add(client, finding())
    body = client.get(PATH, params=Q).json()
    assert body["enabled"] is False and body["webhook_set"] is False and body["emails"] == []
    assert tick(client) == 0 and hook.calls == []


def test_secrets_are_never_returned(client, hook):
    saved = turn_on(client)
    text = json.dumps(saved) + client.get(PATH, params=Q).text
    assert "s3cret" not in text and URL not in text
    assert saved["webhook_set"] and saved["webhook_secret_set"]
    assert saved["webhook_hint"] == "hooks.example.test/...1234"


def test_saving_again_without_a_url_keeps_it_and_empty_clears_it(client, hook):
    turn_on(client)
    kept = client.put(PATH, params=Q, json={"enabled": True}).json()
    assert kept["webhook_set"] and kept["webhook_secret_set"]
    cleared = client.put(PATH, params=Q, json={"enabled": True, "webhook_url": ""}).json()
    assert cleared["webhook_set"] is False


def test_bad_email_and_bad_webhook_are_refused_in_plain_words(client, hook):
    r = client.put(PATH, params=Q, json={"enabled": True, "emails": ["nope"]})
    assert r.status_code == 400 and "email" in r.text.lower()
    r = client.put(PATH, params=Q, json={"enabled": True, "webhook_url": "ftp://x/y"})
    assert r.status_code == 400 and "http" in r.text


def test_private_webhook_addresses_are_refused_unless_allowed():
    assert "private" in channels.check_webhook_url("http://127.0.0.1:9/x", False)
    assert "private" in channels.check_webhook_url("http://10.0.0.5/x", False)
    assert channels.check_webhook_url("https://93.184.216.34/x", False) == ""
    assert channels.check_webhook_url("http://127.0.0.1:9/x", True) == ""


# what is sent, and when


def test_a_new_finding_is_sent_once(client, hook):
    turn_on(client)
    add(client, finding())
    assert tick(client) == 1
    (body,) = hook.bodies()
    assert body["kind"] == "immediate" and body["version"] == 1 and body["app"] == APP
    assert [i["rule_id"] for i in body["items"]] == ["GUARD-009"]
    assert body["items"][0]["numbers"] == {"clicks": 41.0}
    assert tick(client, NOW + 60) == 0 and len(hook.calls) == 1  # not again


def test_findings_that_existed_before_alerts_were_turned_on_are_not_sent(client, hook):
    add(client, finding(), at=NOW - 500)
    turn_on(client)
    assert tick(client) == 0 and hook.calls == []


def test_only_guard_findings_by_default_and_all_when_asked(client, hook):
    turn_on(client)
    add(client, finding(), finding(rule="REQ-001", subject="/apply", title="Errors"))
    tick(client)
    assert [i["rule_id"] for i in hook.bodies()[0]["items"]] == ["GUARD-009"]
    turn_on(client, scope="all")
    tick(client, NOW + 600)
    assert [i["rule_id"] for i in hook.bodies()[1]["items"]] == ["REQ-001"]


def test_snoozed_and_resolved_findings_are_not_sent(client, hook):
    turn_on(client)
    add(client, finding(subject="c_aaaaaaaaaaaa"), finding(subject="c_bbbbbbbbbbbb"))
    with client.app.state.engine.begin() as conn:
        first = insights_store.open_rows(conn, APP, ENV)[0]
        insights_store.snooze(conn, APP, first.id, NOW, load())
    tick(client)
    assert len(hook.bodies()[0]["items"]) == 1


def test_fyi_waits_for_the_daily_digest_and_goes_once(client, hook):
    turn_on(client, digest_hour=15)  # NOW is 13:00 UTC
    add(client, finding(rule="GUARD-003", severity="fyi", subject="tool", title="A tool visited"))
    assert tick(client) == 0 and hook.calls == []
    assert tick(client, NOW + 3 * 3600) == 1  # 16:00, past the digest hour
    assert hook.bodies()[0]["kind"] == "digest"
    assert tick(client, NOW + 3 * 3600 + 120) == 0


def test_digest_hour_uses_the_owners_own_time(client, hook):
    turn_on(client, digest_hour=9, utc_offset_min=-480)  # 9:00 at UTC-8 is 17:00 UTC
    add(client, finding(rule="GUARD-003", severity="fyi", subject="tool", title="A tool visited"))
    assert tick(client, NOW + 3 * 3600) == 0  # 16:00 UTC is only 8:00 for the owner
    assert tick(client, NOW + 5 * 3600) == 1


def test_quiet_hours_hold_messages_until_they_end(client, hook):
    turn_on(client, quiet_enabled=True, quiet_start=12, quiet_end=14)  # NOW is 13:00 UTC
    add(client, finding())
    assert tick(client) == 0 and hook.calls == []
    assert tick(client, NOW + 2 * 3600) == 1  # 15:00: quiet is over, it goes out
    assert len(hook.bodies()[0]["items"]) == 1


def test_action_can_pass_through_quiet_hours_only_when_allowed(client, hook):
    turn_on(client, quiet_enabled=True, quiet_start=12, quiet_end=14)
    add(client, finding(rule="GUARD-002", severity="action", subject="/admin", title="Admin"))
    assert tick(client) == 0
    turn_on(client, quiet_enabled=True, quiet_start=12, quiet_end=14, quiet_allow_action=True)
    assert tick(client, NOW + 60) == 1


def test_quiet_window_that_crosses_midnight():
    s = Settings(app=APP, env=ENV, quiet_enabled=True, quiet_start=22, quiet_end=7)
    at = lambda hour: hour * 3600.0  # noqa: E731 - epoch 0 is midnight UTC
    assert job.in_quiet_hours(s, at(23)) and job.in_quiet_hours(s, at(3))
    assert not job.in_quiet_hours(s, at(7)) and not job.in_quiet_hours(s, at(12))
    s.quiet_start = s.quiet_end = 5
    assert not job.in_quiet_hours(s, at(5))  # same hour twice means no quiet hours


# delivery


def test_webhook_is_signed_when_a_secret_is_set(client, hook):
    turn_on(client)
    add(client, finding())
    tick(client)
    (call,) = hook.calls
    want = hmac.new(b"s3cret", call.content, hashlib.sha256).hexdigest()
    assert call.headers["X-Llmops-Signature"] == f"sha256={want}"


def test_a_failing_webhook_is_retried_later_then_given_up(client, hook):
    turn_on(client)
    add(client, finding())
    hook.status = 500
    assert tick(client) == 0 and len(hook.calls) == 1
    assert tick(client, NOW + 60) == 0 and len(hook.calls) == 1  # too soon to try again
    tick(client, NOW + 400)
    tick(client, NOW + 800)
    assert len(hook.calls) == 3
    hook.status = 200
    assert tick(client, NOW + 1200) == 0 and len(hook.calls) == 3  # gave up, never raised
    log = client.get(f"{PATH}/log", params=Q).json()["items"]
    assert [i["ok"] for i in log] == [False, False, False]
    assert "500" in log[0]["error"]


def test_a_retry_that_works_is_sent_once(client, hook):
    turn_on(client)
    add(client, finding())
    hook.status = 500
    tick(client)
    hook.status = 200
    assert tick(client, NOW + 400) == 1 and tick(client, NOW + 800) == 0


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def test_email_goes_to_the_recipients_in_plain_words(client, hook, monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    cfg = client.app.state.settings
    cfg.smtp_host, cfg.smtp_from, cfg.public_url = (
        "smtp.test",
        "guard@example.test",
        "http://ui.test",
    )
    turn_on(client, webhook_url="", emails=["me@example.test", "you@example.test"])
    add(client, finding())
    assert tick(client) == 1 and hook.calls == []
    (msg,) = FakeSMTP.sent
    assert msg["To"] == "me@example.test, you@example.test" and msg["From"] == "guard@example.test"
    body = msg.get_content()
    assert "Unusual visitor" in body and "never blocks" in body
    assert f"http://ui.test/apps/{APP}/attention" in body
    assert " bot" not in body.lower()


def test_email_without_server_setup_is_not_used(client, hook):
    saved = turn_on(client, webhook_url="", emails=["me@example.test"])
    assert saved["email_available"] is False
    add(client, finding())
    assert tick(client) == 0


# test message and log


def test_the_test_button_sends_a_labelled_message_and_logs_it(client, hook):
    turn_on(client, enabled=False)
    r = client.post(f"{PATH}/test", params=Q)
    assert r.status_code == 200 and r.json()["results"] == [
        {"channel": "webhook", "ok": True, "error": ""}
    ]
    assert hook.bodies()[0]["kind"] == "test" and hook.bodies()[0]["items"] == []
    (entry,) = client.get(f"{PATH}/log", params=Q).json()["items"]
    assert entry["kind"] == "test" and entry["title"] == "Test message" and entry["ok"]


def test_the_test_button_reports_a_failure_and_needs_a_channel(client, hook):
    assert client.post(f"{PATH}/test", params=Q).status_code == 400
    turn_on(client)
    hook.status = 404
    (result,) = client.post(f"{PATH}/test", params=Q).json()["results"]
    assert result["ok"] is False and "404" in result["error"]


def test_the_send_log_names_the_finding(client, hook):
    turn_on(client)
    add(client, finding(title="Unusual visitor"))
    tick(client)
    (entry,) = client.get(f"{PATH}/log", params=Q).json()["items"]
    assert (entry["kind"], entry["title"], entry["ok"]) == ("immediate", "Unusual visitor", True)
