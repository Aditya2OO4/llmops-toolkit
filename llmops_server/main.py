"""llmops ingest server: POST /v1/ingest, GET /v1/services, /healthz, /metrics, /ui."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from llmops_server.config import ServerSettings
from llmops_server.db import DbWriter, make_engine, migrate
from llmops_server.ingest import router as ingest_router
from llmops_server.loki import LokiClient
from llmops_server.registry import REGISTRY
from llmops_server.retention import RetentionJob
from llmops_server.services import ServiceTracker
from llmops_server.services import router as services_router
from llmops_server.ui import router as ui_router

log = logging.getLogger("llmops_server")


def create_app(
    settings: ServerSettings | None = None, loki_transport: httpx.BaseTransport | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg = app.state.settings
        if not cfg.api_key:
            log.warning("LLMOPS_API_KEY is not set: every ingest request will get 401")
        migrate(cfg.db_url)
        engine = make_engine(cfg.db_url)
        client = httpx.Client(transport=loki_transport, timeout=10) if loki_transport else None
        app.state.engine = engine
        app.state.writer = DbWriter(engine, max_queue=cfg.writer_queue_max)
        app.state.loki = LokiClient(cfg.loki_url, max_queue=cfg.loki_queue_max, client=client)
        app.state.writer.start()
        app.state.loki.start()
        retention = RetentionJob(
            engine, cfg.retention_spans_days, cfg.retention_days, cfg.retention_interval_s
        )
        retention.start()
        try:
            yield
        finally:
            retention.stop()
            app.state.loki.stop()
            app.state.writer.stop()
            engine.dispose()

    app = FastAPI(title="llmops-server", lifespan=lifespan)
    app.state.settings = settings or ServerSettings()
    app.state.services = ServiceTracker()
    app.state.started_at = time.time()
    app.include_router(ingest_router)
    app.include_router(services_router)
    app.include_router(ui_router)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics_endpoint() -> Response:
        return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
