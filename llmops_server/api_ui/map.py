"""GET /api/v1/apps/{app}/map: how the app works (docs/UI_API.md U-1, docs/APP_MAP.md).

Reads the step tables only (llmops_server/appmap/read.py): never the raw spans."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from llmops_server.api_ui.models import ErrorResponse, Range
from llmops_server.api_ui.models_map import AppMap
from llmops_server.api_ui.queries import apps as known_apps
from llmops_server.appmap import read

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})
DEFAULT_LIMIT, MAX_LIMIT = 60, 150


@router.get("/apps/{app}/map", response_model=AppMap, response_model_by_alias=True)
def app_map(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AppMap:
    """The steps of the app and the arrows between them, ranked by where the time goes."""
    response.headers["Cache-Control"] = "max-age=15"
    state = request.app.state
    now = getattr(state, "clock", time.time)()
    with state.engine.connect() as conn:
        if env is None:
            envs = [e for s, e, _ in known_apps(conn) if s == app]
            env = envs[0] if envs else "local"
        return read.build(conn, app, env, range, now, limit, state.settings.retention_spans_days)
