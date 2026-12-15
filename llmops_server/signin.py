"""The sign-in gate: with LLMOPS_UI_PASSWORD_HASH set, every caller signs in (ui_auth).

What needs a session: everything the server itself answers apart from ingest and the few public
paths (local_only.open_to_anyone) and the sign-in endpoints: the UI API, the trace page, the API
docs, /metrics. The built UI files (the page shell, scripts, styles, fonts) hold no data and load
without one, so the Login screen can show. Without a password this middleware does nothing.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from llmops_server import local_only
from llmops_server.api_ui import spa
from llmops_server.api_ui.auth import signed_in
from llmops_server.api_ui.router import error_response

AUTH_PATHS = "/api/v1/auth/"
PAGES = ("/ui", "/docs", "/redoc")  # server-rendered pages: send the browser to the Login screen


def free(request: Request) -> bool:
    """Reachable without a session."""
    path = request.url.path
    if local_only.open_to_anyone(path) or path.startswith(AUTH_PATHS):
        return True
    return request.method in ("GET", "HEAD") and not spa.excluded(path)


def refused(request: Request) -> Response:
    path = request.url.path
    if path == "/api" or path.startswith("/api/"):
        return error_response(401, "Sign in first.")
    if request.method == "GET" and any(path == p or path.startswith(p + "/") for p in PAGES):
        target = path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(target, safe='')}", status_code=303)
    return PlainTextResponse("Sign in first.\n", status_code=401)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def signin(request: Request, call_next) -> Response:
        if not app.state.settings.ui_password_hash or free(request) or signed_in(request):
            return await call_next(request)
        return refused(request)
