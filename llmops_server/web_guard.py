"""Browser-side hardening for the screens and the UI API (review-1 F-025).

1. Host check against DNS rebinding: a web page can point its own DNS name at 127.0.0.1 and then
   read the unauthenticated API with the visitor's browser. Such a request carries the attacker's
   name in `Host`. A Host that is a dotted name (not an IP address) must be this server's own: the
   host of LLMOPS_PUBLIC_URL or a name in LLMOPS_ALLOWED_HOSTS. IP addresses and single-word
   names (`localhost`, `llmops-server`, `testserver`) are always fine: nobody can point a public
   name like that at your machine.
2. Origin check on writes: a request that changes data and names another site as its Origin is
   refused (cross-site forms and scripts).
3. Security headers on every response, and a Content-Security-Policy on every HTML page.

Ingest (`/v1/...`), `/healthz`, `/guard.js` and `/metrics` are not checked: other machines and
other sites (the click script) legitimately call them, and they have their own key checks.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

from llmops_server.api_ui.spa import CSP as SPA_CSP

UNCHECKED = ("/healthz", "/guard.js", "/metrics")
DEFAULT_ALLOWED = ("localhost", "host.docker.internal")
# Server-rendered trace page: inline styles only, no scripts, no images, no forms.
TRACE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
FRAME_ONLY_CSP = "frame-ancestors 'none'"  # /docs and /redoc load their viewer from a CDN
MESSAGE = (
    "This address is not one this llmops server answers to. Open it as http://127.0.0.1:<port> or "
    "http://localhost:<port>, or add the name to LLMOPS_ALLOWED_HOSTS (or set LLMOPS_PUBLIC_URL).\n"
)
WRITES = ("POST", "PUT", "PATCH", "DELETE")


def hostname(value: str) -> str:
    """Host name of a `Host` header value ('example.com:8765', '[::1]:8765')."""
    return urlsplit("//" + value.strip()).hostname or ""


def host_ok(host_header: str | None, allowed: set[str]) -> bool:
    try:
        name = hostname(host_header or "").lower()
    except ValueError:
        return False
    if not name:
        return True  # HTTP/1.0 without Host: not a browser
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    return "." not in name or name in allowed or name.endswith(".localhost")


def origin_ok(origin: str | None, host_header: str | None) -> bool:
    """No Origin (curl, SDK, same-origin GET) or an Origin on the same host as the request."""
    if not origin:
        return True
    if origin == "null":
        return False
    try:
        return urlsplit(origin).netloc.lower() == (host_header or "").strip().lower()
    except ValueError:
        return False


def allowed_hosts(public_url: str, extra: str) -> set[str]:
    names = {n.lower() for n in DEFAULT_ALLOWED}
    names |= {n.strip().lower() for n in extra.split(",") if n.strip()}
    if public_url:
        try:
            names.add((urlsplit(public_url).hostname or "").lower())
        except ValueError:
            pass
    return names - {""}


def csp_for(path: str) -> str:
    if path.startswith("/ui"):
        return TRACE_CSP
    if path.startswith(("/docs", "/redoc")):
        return FRAME_ONLY_CSP
    return SPA_CSP


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def web_guard(request: Request, call_next) -> Response:
        path = request.url.path
        checked = not (path.startswith("/v1/") or path in UNCHECKED)
        if checked:
            cfg = app.state.settings
            allowed = allowed_hosts(cfg.public_url, cfg.allowed_hosts)
            host = request.headers.get("host")
            if not host_ok(host, allowed):
                return PlainTextResponse(MESSAGE, status_code=421)
            if request.method in WRITES and not origin_ok(request.headers.get("origin"), host):
                return PlainTextResponse("Cross-site request refused.\n", status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers.setdefault("Content-Security-Policy", csp_for(path))
        return response
