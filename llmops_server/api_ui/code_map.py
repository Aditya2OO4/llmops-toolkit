"""GET /api/v1/apps/{app}/code-map: what the code contains, and what of it ran (docs/UI_API.md U-2).

Off unless LLMOPS_CODE_MAP_ROOT is set. The scan reads that folder with `ast` only (never imports
or runs it) and returns names, the first docstring line and file:line, never function bodies.
Same sign-in rules as every /api/v1 route (local_only.py, signin.py).
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from starlette.exceptions import HTTPException

from llmops_server.api_ui.models import ErrorResponse, Range
from llmops_server.api_ui.models_code_map import CodeMapAnswer
from llmops_server.api_ui.queries import RANGES
from llmops_server.api_ui.queries import apps as known_apps
from llmops_server.appmap import runtime
from llmops_server.codemap import overlay, service
from llmops_server.codemap.build import Options

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})


def options(settings) -> Options:
    return Options(
        include_tests=settings.code_map_include_tests,
        max_files=settings.code_map_max_files,
        max_file_bytes=settings.code_map_max_file_kb * 1024,
        time_budget_s=settings.code_map_time_budget_s,
    )


@router.get("/apps/{app}/code-map", response_model=CodeMapAnswer, response_model_by_alias=True)
def code_map(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
    dir: Annotated[str | None, Query(max_length=200)] = None,
) -> CodeMapAnswer:
    """Every route, task, AI call, database and outside call found in the code, with what ran."""
    response.headers["Cache-Control"] = "max-age=15"
    state = request.app.state
    settings = state.settings
    now = getattr(state, "clock", time.time)()
    if env is None:
        with state.engine.connect() as conn:
            envs = [e for s, e, _ in known_apps(conn) if s == app]
        env = envs[0] if envs else "local"
    answer = {"app": app, "env": env, "range": range, "generated_at": now, "unmapped": []}
    if not settings.code_map_root:
        return CodeMapAnswer(state="off", map=None, **answer)
    try:
        path = service.folder(settings.code_map_root, dir)
    except service.BadDir as exc:
        raise HTTPException(400, str(exc)) from exc
    except service.Unreadable:
        return CodeMapAnswer(state="unreadable", map=None, **answer)
    graph = state.code_map_cache.get(path, options(settings))  # no database connection held
    with state.engine.connect() as conn:
        steps = runtime.totals(conn, app, env, now - RANGES[range], now)
    joined, unmapped = overlay.join(graph, steps)
    return CodeMapAnswer(state="ok", map=joined, **{**answer, "unmapped": unmapped})
