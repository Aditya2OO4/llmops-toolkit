"""A line break in a name inside an alert subject must not stop the email (audit 2026-11-25)."""

from __future__ import annotations

import smtplib

from llmops_server.config import ServerSettings
from llmops_server.notify.channels import send_email


class FakeSMTP:
    sent: list = []

    def __init__(self, *a, **k) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        return None

    def starttls(self) -> None:
        pass

    def send_message(self, msg) -> None:
        FakeSMTP.sent.append(msg)


def test_line_break_in_subject_is_flattened(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    FakeSMTP.sent.clear()
    cfg = ServerSettings(smtp_host="smtp.test", smtp_from="guard@example.com", smtp_starttls=True)
    err = send_email(
        ["me@example.com"], "[shop] task\r\nBcc: evil@example.com failing", "body", cfg
    )
    assert err == ""
    msg = FakeSMTP.sent[0]
    assert msg["Subject"] == "[shop] task Bcc: evil@example.com failing"
    assert msg["Bcc"] is None  # no second header was smuggled in
