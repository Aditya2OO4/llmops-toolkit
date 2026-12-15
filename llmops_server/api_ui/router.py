"""/api/v1 read API for the product UI (docs/UI_API.md). Thin: queries and summary do the work."""

from __future__ import annotations

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from starlette.exceptions import HTTPException

import llmops_toolkit
from llmops_server import beacon, local_only
from llmops_server.api_ui import ai as ai_mod
from llmops_server.api_ui import quality as quality_mod
from llmops_server.api_ui import queries as q
from llmops_server.api_ui import requests as req
from llmops_server.api_ui import summary as summary_mod
from llmops_server.api_ui.models import (
    AppItem,
    AppsResponse,
    ErrorResponse,
    Insight,
    InsightsResponse,
    Range,
    SetupStatus,
    Summary,
)
from llmops_server.api_ui.models_ai import AiUsage, Series, SeriesMetric
from llmops_server.api_ui.models_quality import ChangesResponse, QualityCompare, QualityVersions
from llmops_server.api_ui.models_requests import RequestsResponse, RequestStory
from llmops_server.insights import store
from llmops_server.models_ui import interactions
from llmops_server.trace_data import TRACE_RE

PREFIX = "/api/v1"
ERRORS = {
    404: "not_found",
    400: "bad_request",
    422: "bad_request",
    401: "unauthorized",
    429: "rate_limited",
}
router = APIRouter(prefix=PREFIX, responses={"default": {"model": ErrorResponse}})


def _now(request: Request) -> float:
    return getattr(request.app.state, "clock", time.time)()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def error_response(
    status: int, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    code = ERRORS.get(status, "server_error")
    body = ErrorResponse.model_validate({"error": {"code": code, "message": message}})
    status = 400 if status == 422 else status
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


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
        return error_response(exc.status_code, message, exc.headers)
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
        for app, envs in by_app.items():  # q.apps is newest first: envs[0] is the active env
            env, last = envs[0]
            quiet = now - (last + 60) >= summary_mod.SILENT_AFTER_S
            state = "silent" if quiet else summary_mod.level(store.visible(conn, app, env, now))
            items.append(
                AppItem(
                    app=app,
                    env=env,
                    envs=[e for e, _ in envs],
                    last_event_at=last + 60 if last + 60 < now else now,
                    state=state,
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
    settings = request.app.state.settings
    key = settings.api_key
    with request.app.state.engine.connect() as conn:
        events, first = q.setup_totals(conn)
        seen = list(dict.fromkeys(s for s, _, _ in q.apps(conn)))
        beacons = conn.execute(select(func.count()).select_from(interactions)).scalar_one()
    return SetupStatus(
        server_url=str(request.base_url).rstrip("/"),
        api_key_hint=_hint(key),
        # D4: only to this machine, or to someone signed in (signin.py lets nobody else through)
        api_key=(key or None)
        if local_only.request_is_local(request) or settings.ui_password_hash
        else None,
        events_total=events,
        first_event_at=first,
        apps_seen=seen,
        version=llmops_toolkit.__version__,
        beacon_key=beacon.public_key(request.app.state.settings) or None,
        interactions_total=int(beacons),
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
        return summary_mod.build(conn, app, _env(conn, app, env), range, _now(request))


def _env(conn, app: str, env: str | None) -> str:
    """The requested environment, else the app's most recently active one."""
    if env is not None:
        return env
    envs = [e for s, e, _ in q.apps(conn) if s == app]
    return envs[0] if envs else "local"


@router.get("/apps/{app}/insights", response_model=InsightsResponse)
def app_insights(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    status: Annotated[Literal["open", "resolved"], Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(pattern=r"^\d{1,9}$")] = None,
) -> InsightsResponse:
    """Open findings (snoozed ones last, with snoozed_until set) or resolved ones, newest first."""
    _no_store(response)
    with request.app.state.engine.connect() as conn:
        items, nxt = store.listing(
            conn, app, _env(conn, app, env), status, _now(request), limit, int(cursor or 0)
        )
    return InsightsResponse(items=items, next_cursor=nxt)


@router.post("/apps/{app}/insights/{insight_id}/snooze", response_model=Insight)
def snooze_insight(request: Request, response: Response, app: str, insight_id: str) -> Insight:
    """Hide an open finding for 24 hours. It re-appears earlier if it gets worse."""
    _no_store(response)
    with request.app.state.engine.begin() as conn:
        found = store.snooze(conn, app, insight_id, _now(request), request.app.state.insights_cfg)
    if found is None:
        raise HTTPException(404, "There is no open finding with this id for this app.")
    return found


@router.get("/apps/{app}/requests", response_model=RequestsResponse)
def app_requests(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
    tab: Annotated[req.Tab, Query()] = "failed",
    route: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(pattern=r"^\d{1,9}$")] = None,
) -> RequestsResponse:
    """Failed (newest first), slowest, or recent requests in the range, optionally for one route."""
    _no_store(response)
    now = _now(request)
    with request.app.state.engine.connect() as conn:
        items, nxt, total = req.request_list(
            conn,
            app,
            _env(conn, app, env),
            now - q.RANGES[range],
            now + 60,
            tab,
            route,
            limit,
            int(cursor or 0),
        )
    return RequestsResponse(items=items, next_cursor=nxt, total=total)


@router.get("/requests/{trace_id}", response_model=RequestStory)
def request_story(request: Request, response: Response, trace_id: str) -> RequestStory:
    """Everything that happened in one request: steps, AI use, logs and the raw spans."""
    _no_store(response)
    trace_id = trace_id.strip().lower()
    if not TRACE_RE.match(trace_id):
        raise HTTPException(400, "A request id has 32 characters, 0-9 and a-f.")
    with request.app.state.engine.connect() as conn:
        found = req.story(conn, trace_id)
    if found is None:
        raise HTTPException(404, "There is no request with this id. Stories are kept for 7 days.")
    return found


@router.get("/apps/{app}/ai", response_model=AiUsage)
def app_ai(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
) -> AiUsage:
    """AI spend with its usual, by model and by prompt version, and the most expensive requests."""
    _no_store(response)
    with request.app.state.engine.connect() as conn:
        return ai_mod.ai_usage(conn, app, _env(conn, app, env), range, _now(request))


@router.get("/apps/{app}/series", response_model=Series)
def app_series(
    request: Request,
    response: Response,
    app: str,
    metric: Annotated[SeriesMetric, Query()],
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
) -> Series:
    """One metric over the range, a usual band (same time on earlier days) and change markers."""
    response.headers["Cache-Control"] = "max-age=15"
    with request.app.state.engine.connect() as conn:
        return ai_mod.series(conn, app, _env(conn, app, env), metric, range, _now(request))


@router.get("/apps/{app}/quality/versions", response_model=QualityVersions)
def quality_versions(request: Request, response: Response, app: str) -> QualityVersions:
    """Prompt versions with eval scores, newest first (test runs before live samples)."""
    _no_store(response)
    with request.app.state.engine.connect() as conn:
        return quality_mod.versions(conn, app)


Version = Annotated[str | None, Query(min_length=1, max_length=64)]


@router.get("/apps/{app}/quality/compare", response_model=QualityCompare)
def quality_compare(
    request: Request, response: Response, app: str, a: Version = None, b: Version = None
) -> QualityCompare:
    """Per-check before (a) and after (b), and the cases that got worse. Default: newest two."""
    _no_store(response)
    with request.app.state.engine.connect() as conn:
        found = quality_mod.compare(conn, app, a, b)
    if found is None:
        raise HTTPException(404, "Two different prompt versions with test results are needed.")
    return found


@router.get("/apps/{app}/changes", response_model=ChangesResponse)
def app_changes(
    request: Request,
    response: Response,
    app: str,
    env: Annotated[str | None, Query(max_length=32)] = None,
    range: Annotated[Range, Query()] = "24h",  # the API parameter is called range
) -> ChangesResponse:
    """Prompt versions that started being used in the range (chart markers)."""
    _no_store(response)
    now = _now(request)
    with request.app.state.engine.connect() as conn:
        env = _env(conn, app, env)
        items = summary_mod.changes(conn, app, env, now - q.RANGES[range], now + 60)
    return ChangesResponse(app=app, env=env, range=range, items=items)
