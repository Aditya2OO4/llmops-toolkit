"""llmops server: /v1/ingest, /v1/services, /healthz, /metrics, /ui, /api/v1, product UI at /."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path

import httpx
from fastapi import FastAPI, Response
from fastapi.middleware.gzip import GZipMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from llmops_server import batch_ids, beacon, local_only, signin, ui_auth, web_guard
from llmops_server.api_ui import queries as ui_queries
from llmops_server.api_ui import spa
from llmops_server.api_ui.advanced import router as advanced_router
from llmops_server.api_ui.alerts import router as alerts_router
from llmops_server.api_ui.auth import router as auth_router
from llmops_server.api_ui.code_map import router as code_map_router
from llmops_server.api_ui.guard import router as guard_router
from llmops_server.api_ui.map import router as map_router
from llmops_server.api_ui.router import router as api_ui_router
from llmops_server.appmap.rebuild import rebuild_if_empty as map_if_empty
from llmops_server.auth import weak_key
from llmops_server.backfill import backfill_if_empty
from llmops_server.codemap import service as codemap_service
from llmops_server.config import ServerSettings
from llmops_server.db import DbWriter, make_engine, migrate
from llmops_server.ingest import router as ingest_router
from llmops_server.insights import config as insights_config
from llmops_server.insights.evaluator import InsightsJob
from llmops_server.loki import LokiClient
from llmops_server.notify.job import NotifyJob
from llmops_server.registry import REGISTRY
from llmops_server.retention import RetentionJob
from llmops_server.services import ServiceTracker
from llmops_server.services import router as services_router
from llmops_server.ui import router as ui_router

log = logging.getLogger("llmops_server")


def _warn_about_config(cfg: ServerSettings) -> None:
    if not cfg.api_key:
        log.warning("LLMOPS_API_KEY is not set: every ingest request will get 401")
    elif weak_key(cfg.api_key):
        log.warning(
            "LLMOPS_API_KEY is short or looks like a placeholder: anyone who can reach "
            "the ingest address could guess it. `llmops up` makes a random one; or use "
            'python -c "import secrets; print(secrets.token_urlsafe(24))".'
        )
    if cfg.ui_password_hash and not ui_auth.valid_hash(cfg.ui_password_hash):
        log.warning(
            "LLMOPS_UI_PASSWORD_HASH is not a hash from `llmops password`: nobody can sign in"
        )
    elif cfg.allow_remote_ui and not cfg.ui_password_hash:
        log.warning(
            "LLMOPS_ALLOW_REMOTE_UI=true: the screens and the UI API answer any address that "
            "reaches this server, and there is no password. Run `llmops password`, or keep your "
            "own access control in front."
        )
    if cfg.beacon_key and not beacon.public_key(cfg):
        log.warning("LLMOPS_BEACON_KEY ignored: shorter than 16 or equal to the API key")


@cache
def _guard_js() -> str:
    return (Path(__file__).parent / "guard" / "guard.js").read_text(encoding="utf-8")


def create_app(
    settings: ServerSettings | None = None, loki_transport: httpx.BaseTransport | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg = app.state.settings
        _warn_about_config(cfg)

        def clock() -> float:  # tests move time through app.state.clock
            return getattr(app.state, "clock", time.time)()

        migrate(cfg.db_url)
        engine = make_engine(cfg.db_url)
        try:  # first start after upgrading: fill the UI rollups from existing data
            backfill_if_empty(engine)
        except Exception as exc:  # noqa: BLE001 - the UI is optional; ingest must start
            log.warning("rollup backfill failed (%s); run `llmops backfill`", exc)
        try:  # the App map from spans stored before it existed
            map_if_empty(engine)
        except Exception as exc:  # noqa: BLE001
            log.warning("app map backfill failed (%s); run `llmops backfill`", exc)
        try:  # apps that sent authenticated events before this start (rollups never hold beacons)
            with engine.connect() as conn:
                app.state.known_apps.add(s for s, _, _ in ui_queries.apps(conn))
        except Exception as exc:  # noqa: BLE001 - beacon reports wait for the next SDK event
            log.warning("could not read known apps (%s)", type(exc).__name__)
        client = httpx.Client(transport=loki_transport, timeout=10) if loki_transport else None
        app.state.engine = engine
        app.state.writer = DbWriter(
            engine, max_queue=cfg.writer_queue_max, max_bytes=cfg.writer_queue_max_bytes
        )
        app.state.loki = LokiClient(
            cfg.loki_url,
            max_queue=cfg.loki_queue_max,
            client=client,
            max_bytes=cfg.loki_queue_max_bytes,
        )
        app.state.writer.start()
        app.state.loki.start()
        retention = RetentionJob.from_settings(engine, cfg)
        retention.start()
        insights_job = InsightsJob(engine, app.state.insights_cfg, cfg.insights_interval_s, clock)
        insights_job.start()
        notify_job = NotifyJob(engine, cfg, clock)
        notify_job.start()
        try:
            yield
        finally:
            notify_job.stop()
            insights_job.stop()
            retention.stop()
            app.state.loki.stop()
            app.state.writer.stop()
            engine.dispose()

    app = FastAPI(title="llmops-server", lifespan=lifespan)
    # The UI's script and styles are ~330 KB as files and ~125 KB compressed: on a phone that is
    # about a second sooner on screen. Only responses to clients that ask for gzip are compressed.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    local_only.install(app)  # no password: screens and the UI API only for loopback callers
    signin.install(app)  # a password: every caller signs in
    web_guard.install(app)  # Host / Origin checks and security headers (review-1 F-025)
    app.state.settings = settings or ServerSettings()
    app.state.known_apps = beacon.KnownApps()
    cfg = app.state.settings
    app.state.beacon_limiter = beacon.Limiter(cfg.beacon_max_per_prefix)
    app.state.beacon_budget = beacon.Budget(cfg.beacon_max_per_minute, cfg.beacon_max_per_day)
    app.state.recent_batches = batch_ids.RecentBatches()
    app.state.signin_attempts = ui_auth.Attempts()
    app.state.code_map_cache = codemap_service.Cache()
    app.state.insights_cfg = insights_config.load(
        cfg.insights_config,
        cfg.insights_resolve_after_s or None,
        cfg.guard_config,
        cfg.guard_browser_rules,
    )
    app.state.services = ServiceTracker()
    app.state.started_at = time.time()
    app.include_router(ingest_router)
    app.include_router(services_router)
    app.include_router(ui_router)
    app.include_router(api_ui_router)
    app.include_router(advanced_router)
    app.include_router(guard_router)
    app.include_router(alerts_router)
    app.include_router(map_router)
    app.include_router(code_map_router)
    app.include_router(auth_router)

    @app.get("/guard.js", include_in_schema=False)
    def guard_js() -> Response:
        script = _guard_js()
        headers = {"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"}
        return Response(script, media_type="application/javascript", headers=headers)

    spa.install(
        app, Path(app.state.settings.ui_dir) if app.state.settings.ui_dir else spa.DEFAULT_DIR
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics_endpoint() -> Response:
        return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
