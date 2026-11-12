"""Guard: an anonymous visitor id for request spans (docs/GUARD.md Section 1a).

`client.id` is a keyed hash of (IP prefix, user-agent). The raw IP and user-agent never leave the
host app. `client.ua_family` is a short, bounded label for the kind of client. Everything here is
guarded: it returns {} on any problem and never raises into a request.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import re
from typing import Any

# Fallback per process; Settings.guard_salt (LLMOPS_GUARD_SALT) keeps ids stable across restarts.
_SALT = os.urandom(16).hex()
# Clients that say what they are (docs/GUARD.md GUARD-003). Lower-case token -> family label.
DECLARED = {
    "gptbot": "GPTBot",
    "chatgpt-user": "ChatGPT-User",
    "oai-searchbot": "OAI-SearchBot",
    "claudebot": "ClaudeBot",
    "claude-user": "Claude-User",
    "claude-web": "Claude-Web",
    "anthropic-ai": "anthropic-ai",
    "perplexitybot": "PerplexityBot",
    "perplexity-user": "Perplexity-User",
    "google-extended": "Google-Extended",
    "bytespider": "Bytespider",
    "ccbot": "CCBot",
    "amazonbot": "Amazonbot",
}
_TOOLS = re.compile(
    r"curl|wget|python-requests|python-httpx|httpx|aiohttp|go-http-client|postman|okhttp"
)
_CRAWLER = re.compile(r"bot|spider|crawl|slurp")


def ua_family(user_agent: str) -> str:
    ua = user_agent.lower()
    for token, label in DECLARED.items():
        if token in ua:
            return label
    if _CRAWLER.search(ua):
        return "crawler"
    if _TOOLS.search(ua):
        return "tool"
    return "browser" if ua.startswith("mozilla/") else "other"


def _prefix(host: str) -> str:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "unknown"
    bits = 24 if ip.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{bits}", strict=False).network_address)


def client_attrs(scope: dict[str, Any], salt: str = "") -> dict[str, str]:
    try:
        client = scope.get("client")
        host = client[0] if client else ""
        ua = ""
        for name, value in scope.get("headers") or []:
            if name == b"user-agent":
                ua = value.decode("latin-1")[:300]
                break
        key = (salt or os.environ.get("LLMOPS_GUARD_SALT") or _SALT).encode()  # env: no init() yet
        digest = hmac.new(key, f"{_prefix(host)}|{ua}".encode(), hashlib.sha256).hexdigest()
        return {"client.id": f"c_{digest[:12]}", "client.ua_family": ua_family(ua)}
    except Exception:  # noqa: BLE001 - FR1
        return {}
