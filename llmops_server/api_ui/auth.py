"""Sign-in endpoints (docs/UI_API.md "Sign-in"); the rules are in llmops_server/ui_auth.py.

GET  /api/v1/auth/status  -> {required, signed_in}
POST /api/v1/auth/login   {password} -> 204 and the session cookie; 401 wrong; 429 too many tries
POST /api/v1/auth/logout  -> 204, the cookie is removed
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Request, Response
from pydantic import Field
from starlette.exceptions import HTTPException

from llmops_server import ui_auth
from llmops_server.api_ui.models import ErrorResponse, _Model

router = APIRouter(prefix="/api/v1/auth", responses={"default": {"model": ErrorResponse}})
WAIT_S = 60


class AuthStatus(_Model):
    required: bool  # this server has a password
    signed_in: bool  # this browser has a valid session (always true when none is required)


class LoginRequest(_Model):
    password: str = Field(min_length=1, max_length=1024)


def _stored(request: Request) -> str:
    return request.app.state.settings.ui_password_hash


def signed_in(request: Request) -> bool:
    stored = _stored(request)
    if not stored:
        return False
    max_age = request.app.state.settings.ui_session_hours * 3600
    cookie = request.cookies.get(ui_auth.COOKIE)
    return ui_auth.session_ok(cookie, stored, time.time(), max_age)


@router.get("/status", response_model=AuthStatus)
def status(request: Request, response: Response) -> AuthStatus:
    response.headers["Cache-Control"] = "no-store"
    required = bool(_stored(request))
    return AuthStatus(required=required, signed_in=signed_in(request) if required else True)


@router.post("/login", status_code=204)
def login(body: LoginRequest, request: Request) -> Response:
    stored = _stored(request)
    if not stored:
        raise HTTPException(400, "This server has no password: the screens need no sign-in.")
    attempts: ui_auth.Attempts = request.app.state.signin_attempts
    caller = request.client.host if request.client else "?"
    if attempts.blocked(caller):
        raise HTTPException(
            429, "Too many tries. Wait a minute, then try again.", {"Retry-After": str(WAIT_S)}
        )
    if not ui_auth.verify_password(body.password, stored):
        attempts.failed(caller)
        raise HTTPException(401, "That password is not right.")
    response = Response(status_code=204)
    hours = request.app.state.settings.ui_session_hours
    response.set_cookie(
        ui_auth.COOKIE,
        ui_auth.make_session(stored, time.time()),
        max_age=int(hours * 3600),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    return response


@router.post("/logout", status_code=204)
def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(ui_auth.COOKIE, path="/", httponly=True, samesite="lax")
    return response
