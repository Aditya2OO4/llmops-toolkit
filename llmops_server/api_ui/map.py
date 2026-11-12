"""GET /api/v1/apps/{app}/map: how the app works (docs/UI_API.md U-1, docs/APP_MAP.md).

A0: the contract only. The endpoint answers `state: "empty"` for every app until A2/A3 fill the
step tables; the shape, the golden examples and the generated UI types are already final.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from llmops_server.api_ui.models import ErrorResponse, Range
from llmops_server.api_ui.models_map import AppMap, Hidden, Highlights
from llmops_server.api_ui.queries import apps as known_apps

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})
DEFAULT_LIMIT, MAX_LIMIT = 60, 150


def empty_map(app: str, env: str, range_: Range, now: float) -> AppMap:
    return AppMap(
        app=app,
        env=env,
        range=range_,
        generated_at=now,
        state="empty",
        requests=0,
        highlights=Highlights(slowest=None, costliest=None, failing=None),
        steps=[],
        edges=[],
        hidden=Hidden(steps=0, edges=0),
        explain_available=False,
    )


@router.get("/apps/{app}/map", response_model=AppMap, response_model_by_alias=True)
def app_map(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AppMap:
    """The steps of the app and the arrows between them (A0: always empty)."""
    response.headers["Cache-Control"] = "max-age=15"
    now = getattr(request.app.state, "clock", time.time)()
    with request.app.state.engine.connect() as conn:
        envs = [e for s, e, _ in known_apps(conn) if s == app]
    return empty_map(app, env or (envs[0] if envs else "local"), range, now)
