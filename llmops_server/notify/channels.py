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
from urllib.parse import urlparse, urlunparse

import httpx

from llmops_server.config import ServerSettings

TIMEOUT_S = 5.0


def resolve_webhook(url: str, allow_private: bool) -> tuple[str, str]:
    """(reason, address). `reason` is empty when the URL is acceptable, else plain words.
    `address` is the checked IP to connect to ("" when private addresses are allowed): the request
    goes to exactly this address, so a name that answers differently a moment later cannot send it
    somewhere private (review-1 F-024)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The webhook address must start with http:// or https://.", ""
    if allow_private:
        return "", ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(parts.hostname, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return "That address could not be found.", ""
    addresses = [str(info[4][0]).split("%")[0] for info in infos]
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            return "Webhooks to private or local addresses are turned off on this server.", ""
    return ("", addresses[0]) if addresses else ("That address could not be found.", "")


def check_webhook_url(url: str, allow_private: bool) -> str:
    """Empty when the address is acceptable, else a plain-words reason (also used on save)."""
    return resolve_webhook(url, allow_private)[0]


def pinned_request(url: str, address: str) -> tuple[str, dict[str, str], dict]:
    """The URL with the host replaced by `address`, the original Host header, and the extensions
    that keep TLS checking the certificate for the original name."""
    parts = urlparse(url)
    userinfo = parts.netloc.rpartition("@")[0]
    host = f"[{address}]" if ":" in address else address
    netloc = (userinfo + "@" if userinfo else "") + host + (f":{parts.port}" if parts.port else "")
    original = parts.hostname or ""
    host_header = original + (f":{parts.port}" if parts.port else "")
    return (
        urlunparse(parts._replace(netloc=netloc)),
        {"Host": host_header},
        {"sni_hostname": original},
    )


def email_available(cfg: ServerSettings) -> bool:
    return bool(cfg.smtp_host and cfg.smtp_from)


def send_webhook(
    url: str,
    secret: str,
    payload: dict,
    cfg: ServerSettings,
    client: httpx.Client | None = None,
) -> str:
    reason, address = resolve_webhook(url, cfg.notify_allow_private)
    if reason:
        return reason
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "llmops-guard/1"}
    if secret:
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers["X-Llmops-Signature"] = f"sha256={digest}"
    target, extra = url, {}
    if address:  # connect to the address that was checked, not to a second lookup of the name
        target, host_header, extensions = pinned_request(url, address)
        headers |= host_header
        extra = {"extensions": extensions}
    post = client.post if client is not None else httpx.post
    try:
        if extra and client is None:
            with httpx.Client(timeout=TIMEOUT_S) as pinned:
                r = pinned.post(target, content=body, headers=headers, **extra)
        else:
            r = post(target, content=body, headers=headers, timeout=TIMEOUT_S, **extra)
    except httpx.HTTPError as exc:
        return f"The webhook could not be reached ({type(exc).__name__})."
    if r.status_code >= 300:
        return f"The webhook answered with status {r.status_code}."
    return ""


def send_email(to: list[str], subject: str, text: str, cfg: ServerSettings) -> str:
    if not email_available(cfg):
        return "Email is not set up on this server (LLMOPS_SMTP_HOST and LLMOPS_SMTP_FROM)."
    msg = EmailMessage()
    # Names that come from ingested data may hold a line break; Python refuses such a header.
    one_line = " ".join(subject.split())
    msg["From"], msg["To"], msg["Subject"] = cfg.smtp_from, ", ".join(to), one_line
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
