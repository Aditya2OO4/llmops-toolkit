"""Without a password (no `llmops password`; F-006, D4) the screens stay on this machine.

Unless LLMOPS_ALLOW_REMOTE_UI=true, everything except what other machines legitimately need (ingest
and `/v1/services` with the API key, `/healthz`, `/guard.js`) answers 403 to a caller that is not
on a loopback address: the UI, `/api/v1` (reads and writes), `/ui`, `/docs`, `/metrics`. The full
API key on Setup is only ever sent to a loopback caller, even when remote screens are allowed.
"""

from __future__ import annotations

import ipaddress

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

OPEN_PATHS = ("/healthz", "/guard.js")
MESSAGE = (
    "This llmops server shows its screens only on the computer it runs on: it has no password. "
    "Open it there (or through an SSH tunnel), or run `llmops password` on the server so people "
    "can sign in from anywhere, or set LLMOPS_ALLOW_REMOTE_UI=true if your own access control sits "
    "in front of it.\n"
)


def is_loopback(host: str | None) -> bool:
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def request_is_local(request: Request) -> bool:
    return is_loopback(request.client.host if request.client else None)


def open_to_anyone(path: str) -> bool:
    return path in OPEN_PATHS or path.startswith("/v1/")


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def local_only(request: Request, call_next) -> Response:
        allowed = (
            app.state.settings.allow_remote_ui
            or bool(app.state.settings.ui_password_hash)  # signin.py checks every caller instead
            or open_to_anyone(request.url.path)
            or request_is_local(request)
        )
        if allowed:
            return await call_next(request)
        return PlainTextResponse(MESSAGE, status_code=403)
