"""/api/v1 read API for the product UI (docs/UI_API.md). Thin: queries and summary do the work."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

import llmops_toolkit
from llmops_server.api_ui import queries as q
from llmops_server.api_ui import summary as summary_mod
from llmops_server.api_ui.models import (
    AppItem,
    AppsResponse,
    ErrorResponse,
    Range,
    SetupStatus,
    Summary,
)

PREFIX = "/api/v1"
ERRORS = {404: "not_found", 400: "bad_request", 422: "bad_request", 401: "unauthorized"}
router = APIRouter(prefix=PREFIX, responses={"default": {"model": ErrorResponse}})


def _now(request: Request) -> float:
    return getattr(request.app.state, "clock", time.time)()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def error_response(status: int, message: str) -> JSONResponse:
    code = ERRORS.get(status, "server_error")
    body = ErrorResponse.model_validate({"error": {"code": code, "message": message}})
    return JSONResponse(status_code=400 if status == 422 else status, content=body.model_dump())


def api_error(request: Request, exc: Exception) -> JSONResponse | None:
    """Plain-sentence errors for /api paths; None means "use FastAPI's default"."""
    if not request.url.path.startswith(PREFIX + "/") and request.url.path != PREFIX:
        return None
    if isinstance(exc, RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ())[1:]) or "request"
        return error_response(422, f"The value of {where} is not valid.")
    if isinstance(exc, HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        if exc.status_code == 404 and message == "Not Found":
            message = "There is nothing at this address."
        return error_response(exc.status_code, message)
    return None


@router.get("/apps", response_model=AppsResponse)
def list_apps(request: Request, response: Response) -> AppsResponse:
    _no_store(response)
    now = _now(request)
    by_app: dict[str, list[tuple[str, float]]] = {}
    with request.app.state.engine.connect() as conn:
        for service, env, ts in q.apps(conn):
            by_app.setdefault(service, []).append((env, ts))
    items = []
    for app, envs in by_app.items():  # q.apps is newest first, so envs[0] is the active env
        last = envs[0][1]
        quiet = now - (last + 60) >= summary_mod.SILENT_AFTER_S
        items.append(
            AppItem(
                app=app,
                env=envs[0][0],
                envs=[e for e, _ in envs],
                last_event_at=last + 60 if last + 60 < now else now,
                state="silent" if quiet else "ok",
            )
        )
    return AppsResponse(items=items, next_cursor=None)


def _hint(key: str) -> str | None:
    if not key:
        return None
    return f"{key[:4]}...{key[-2:]}" if len(key) >= 10 else "set"


@router.get("/setup/status", response_model=SetupStatus)
def setup_status(request: Request, response: Response) -> SetupStatus:
    _no_store(response)
    key = request.app.state.settings.api_key
    with request.app.state.engine.connect() as conn:
        events, first = q.setup_totals(conn)
        seen = list(dict.fromkeys(s for s, _, _ in q.apps(conn)))
    return SetupStatus(
        server_url=str(request.base_url).rstrip("/"),
        api_key_hint=_hint(key),
        api_key=key or None,
        events_total=events,
        first_event_at=first,
        apps_seen=seen,
        version=llmops_toolkit.__version__,
    )


@router.get("/apps/{app}/summary", response_model=Summary)
def app_summary(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
) -> Summary:
    _no_store(response)
    with request.app.state.engine.connect() as conn:
        if env is None:
            envs = [e for s, e, _ in q.apps(conn) if s == app]
            env = envs[0] if envs else "local"
        return summary_mod.build(conn, app, env, range, _now(request))
