"""Guard endpoints (docs/GUARD.md Section 5, docs/UI_API.md "Guard"): the ignore list.

POST   /api/v1/apps/{app}/guard/ignored   {client, route?}  -> ignore a client (or a page)
GET    /api/v1/apps/{app}/guard/ignored                      -> what is ignored
DELETE /api/v1/apps/{app}/guard/ignored?client=&route=      -> undo
Ignoring never blocks a visitor: it only stops Guard from telling you about them.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field
from starlette.exceptions import HTTPException

from llmops_server.api_ui import queries as q
from llmops_server.api_ui.models import ErrorResponse, _Model
from llmops_server.guard import store

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})
CLIENT = r"^c_[0-9a-f]{12}$"


class IgnoreRequest(_Model):
    client: str = Field(pattern=CLIENT)
    route: str = Field(default="", max_length=200)  # empty = the whole client


class Ignored(_Model):
    client: str
    route: str
    created_at: float


class IgnoredResponse(_Model):
    items: list[Ignored]
    resolved: int = 0  # findings closed by this change


def _env(conn, app: str, env: str | None) -> str:
    if env is not None:
        return env
    envs = [e for s, e, _ in q.apps(conn) if s == app]
    return envs[0] if envs else "local"


def _items(conn, app: str, env: str) -> list[Ignored]:
    return [Ignored(client=c, route=r, created_at=t) for c, r, t in store.listing(conn, app, env)]


@router.get("/apps/{app}/guard/ignored", response_model=IgnoredResponse)
def list_ignored(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
) -> IgnoredResponse:
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.engine.connect() as conn:
        return IgnoredResponse(items=_items(conn, app, _env(conn, app, env)))


@router.post("/apps/{app}/guard/ignored", response_model=IgnoredResponse)
def add_ignored(
    request: Request,
    response: Response,
    app: str,
    body: IgnoreRequest,
    env: Annotated[str | None, Query(max_length=32)] = None,
) -> IgnoredResponse:
    response.headers["Cache-Control"] = "no-store"
    now = getattr(request.app.state, "clock", time.time)()
    with request.app.state.engine.begin() as conn:
        env = _env(conn, app, env)
        resolved = store.ignore(conn, app, env, body.client, body.route, now)
        return IgnoredResponse(items=_items(conn, app, env), resolved=resolved)


@router.delete("/apps/{app}/guard/ignored", response_model=IgnoredResponse)
def remove_ignored(
    request: Request,
    response: Response,
    app: str,
    client: Annotated[str, Query(pattern=CLIENT)],
    route: Annotated[str, Query(max_length=200)] = "",
    env: Annotated[str | None, Query(max_length=32)] = None,
) -> IgnoredResponse:
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.engine.begin() as conn:
        env = _env(conn, app, env)
        if not store.unignore(conn, app, env, client, route):
            raise HTTPException(404, "That visitor is not on the ignore list.")
        return IgnoredResponse(items=_items(conn, app, env))
