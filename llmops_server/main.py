"""Stub ingest server (Phase 1): health + metrics only. Ingest arrives in Phase 2."""

from __future__ import annotations

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest

REGISTRY = CollectorRegistry()
_up = Gauge("llmops_server_up", "Always 1 while the server runs.", registry=REGISTRY)
_up.set(1)

app = FastAPI(title="llmops-server")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
