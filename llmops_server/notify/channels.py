"""The two ways out: a signed JSON webhook and plain-text email.

Neither raises into the caller: each returns an error sentence, or "" when delivered.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import smtplib
import socket
from email.message import EmailMessage
from urllib.parse import urlparse

import httpx

from llmops_server.config import ServerSettings

TIMEOUT_S = 5.0


def check_webhook_url(url: str, allow_private: bool) -> str:
    """Empty when the address is acceptable, else a plain-words reason (also used on save)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The webhook address must start with http:// or https://."
    if allow_private:
        return ""
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return "That address could not be found."
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if not ip.is_global:
            return "Webhooks to private or local addresses are turned off on this server."
    return ""


def email_available(cfg: ServerSettings) -> bool:
    return bool(cfg.smtp_host and cfg.smtp_from)


def send_webhook(
    url: str,
    secret: str,
    payload: dict,
    cfg: ServerSettings,
    client: httpx.Client | None = None,
) -> str:
    reason = check_webhook_url(url, cfg.notify_allow_private)
    if reason:
        return reason
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "llmops-guard/1"}
    if secret:
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers["X-Llmops-Signature"] = f"sha256={digest}"
    post = client.post if client is not None else httpx.post
    try:
        r = post(url, content=body, headers=headers, timeout=TIMEOUT_S)
    except httpx.HTTPError as exc:
        return f"The webhook could not be reached ({type(exc).__name__})."
    if r.status_code >= 300:
        return f"The webhook answered with status {r.status_code}."
    return ""


def send_email(to: list[str], subject: str, text: str, cfg: ServerSettings) -> str:
    if not email_available(cfg):
        return "Email is not set up on this server (LLMOPS_SMTP_HOST and LLMOPS_SMTP_FROM)."
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg.smtp_from, ", ".join(to), subject
    msg.set_content(text)
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
            if cfg.smtp_starttls:
                smtp.starttls()
            if cfg.smtp_user:
                smtp.login(cfg.smtp_user, cfg.smtp_password)
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        return f"The email could not be sent ({type(exc).__name__})."
    return ""
