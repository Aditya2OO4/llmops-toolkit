"""Alert settings (docs/GUARD.md Section 7, docs/UI_API.md "Alerts"). Notify only.

GET  /api/v1/apps/{app}/alerts        -> settings (secrets are never returned, only "is set")
PUT  /api/v1/apps/{app}/alerts        -> save; webhook_url / webhook_secret null = keep, "" = clear
POST /api/v1/apps/{app}/alerts/test   -> send a clearly labelled test message now
GET  /api/v1/apps/{app}/alerts/log    -> the last 20 sends
SMTP credentials are server environment variables, never part of this API.
"""

from __future__ import annotations

import re
import time
from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field
from sqlalchemy import select
from starlette.exceptions import HTTPException

from llmops_server.api_ui.guard import _env
from llmops_server.api_ui.models import ErrorResponse, _Model
from llmops_server.models_ui import insights
from llmops_server.notify import channels, job, store
from llmops_server.ui_view import epoch

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})
EMAIL = re.compile(r"^[^@\s]{1,100}@[^@\s]{1,100}\.[^@\s]{2,20}$")
Env = Annotated[str | None, Query(max_length=32)]


class AlertSettings(_Model):
    enabled: bool
    scope: Literal["guard", "all"]
    webhook_set: bool
    webhook_hint: str  # host and last characters only, e.g. "hooks.example.com/...a1b2"
    webhook_secret_set: bool
    emails: list[str]
    quiet_enabled: bool
    quiet_start: int
    quiet_end: int
    quiet_allow_action: bool
    utc_offset_min: int
    digest_hour: int
    email_available: bool  # the server has SMTP set up
    updated_at: float | None


class AlertSettingsIn(_Model):
    enabled: bool
    scope: Literal["guard", "all"] = "guard"
    webhook_url: str | None = Field(default=None, max_length=500)
    webhook_secret: str | None = Field(default=None, max_length=200)
    emails: list[str] = Field(default_factory=list, max_length=5)
    quiet_enabled: bool = False
    quiet_start: int = Field(default=22, ge=0, le=23)
    quiet_end: int = Field(default=7, ge=0, le=23)
    quiet_allow_action: bool = False
    utc_offset_min: int = Field(default=0, ge=-720, le=840)
    digest_hour: int = Field(default=9, ge=0, le=23)


class SendResult(_Model):
    channel: Literal["webhook", "email"]
    ok: bool
    error: str


class SendTestResponse(_Model):
    results: list[SendResult]


class SendLogItem(_Model):
    ts: float
    channel: Literal["webhook", "email"]
    kind: Literal["immediate", "digest", "test"]
    ok: bool
    error: str
    title: str  # the finding sent, or "Test message"


class SendLogResponse(_Model):
    items: list[SendLogItem]


def _hint(url: str) -> str:
    if not url:
        return ""
    parts = urlparse(url)
    return f"{parts.hostname}/...{url[-4:]}"


def _view(s: store.Settings, request: Request) -> AlertSettings:
    return AlertSettings(
        enabled=s.enabled,
        scope=s.scope,  # type: ignore[arg-type]
        webhook_set=bool(s.webhook_url),
        webhook_hint=_hint(s.webhook_url),
        webhook_secret_set=bool(s.webhook_secret),
        emails=s.emails,
        quiet_enabled=s.quiet_enabled,
        quiet_start=s.quiet_start,
        quiet_end=s.quiet_end,
        quiet_allow_action=s.quiet_allow_action,
        utc_offset_min=s.utc_offset_min,
        digest_hour=s.digest_hour,
        email_available=channels.email_available(request.app.state.settings),
        updated_at=s.updated_at or None,
    )


@router.get("/apps/{app}/alerts", response_model=AlertSettings)
def get_alerts(request: Request, response: Response, app: str, env: Env = None) -> AlertSettings:
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.engine.connect() as conn:
        return _view(store.get(conn, app, _env(conn, app, env)), request)


@router.put("/apps/{app}/alerts", response_model=AlertSettings)
def put_alerts(
    request: Request, response: Response, app: str, body: AlertSettingsIn, env: Env = None
) -> AlertSettings:
    response.headers["Cache-Control"] = "no-store"
    cfg = request.app.state.settings
    now = getattr(request.app.state, "clock", time.time)()
    emails = [e.strip() for e in body.emails if e.strip()]
    if any(not EMAIL.match(e) for e in emails):
        raise HTTPException(400, "One of the email addresses does not look right.")
    if body.webhook_url and (
        reason := channels.check_webhook_url(body.webhook_url, cfg.notify_allow_private)
    ):
        raise HTTPException(400, reason)
    with request.app.state.engine.begin() as conn:
        env = _env(conn, app, env)
        old = store.get(conn, app, env)
        new = store.Settings(
            app=app,
            env=env,
            enabled=body.enabled,
            scope=body.scope,
            webhook_url=old.webhook_url if body.webhook_url is None else body.webhook_url.strip(),
            webhook_secret=old.webhook_secret
            if body.webhook_secret is None
            else body.webhook_secret,
            emails=emails,
            quiet_enabled=body.quiet_enabled,
            quiet_start=body.quiet_start,
            quiet_end=body.quiet_end,
            quiet_allow_action=body.quiet_allow_action,
            utc_offset_min=body.utc_offset_min,
            digest_hour=body.digest_hour,
        )
        return _view(store.save(conn, new, now), request)


@router.post("/apps/{app}/alerts/test", response_model=SendTestResponse)
def test_alerts(
    request: Request, response: Response, app: str, env: Env = None
) -> SendTestResponse:
    response.headers["Cache-Control"] = "no-store"
    cfg = request.app.state.settings
    now = getattr(request.app.state, "clock", time.time)()
    client = getattr(request.app.state, "notify_client", None)
    with request.app.state.engine.connect() as conn:
        env = _env(conn, app, env)
        s = store.get(conn, app, env)
    wanted = job.active_channels(s, cfg)
    if not wanted:
        raise HTTPException(
            400,
            "Add a webhook address or an email address (with email set up on the server) first.",
        )
    results: list[SendResult] = []
    with request.app.state.engine.begin() as conn:
        for channel in wanted:
            error = job.deliver(channel, s, "test", [], cfg, now, client)
            store.record(conn, app, env, None, channel, "test", error, now)
            results.append(SendResult(channel=channel, ok=not error, error=error))  # type: ignore[arg-type]
    return SendTestResponse(results=results)


@router.get("/apps/{app}/alerts/log", response_model=SendLogResponse)
def alert_log(request: Request, response: Response, app: str, env: Env = None) -> SendLogResponse:
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.engine.connect() as conn:
        env = _env(conn, app, env)
        rows = store.recent(conn, app, env)
        ids = [r.insight_id for r in rows if r.insight_id]
        titles = {}
        if ids:
            q = select(insights.c.id, insights.c.title).where(insights.c.id.in_(ids))
            titles = {i: t for i, t in conn.execute(q)}
    items = [
        SendLogItem(
            ts=epoch(r.ts),
            channel=r.channel,
            kind=r.kind,
            ok=r.status == "sent",
            error=r.error,
            title=titles.get(r.insight_id, "Test message" if r.kind == "test" else "A finding"),
        )
        for r in rows
    ]
    return SendLogResponse(items=items)
