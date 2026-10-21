"""GET /api/v1/advanced: component health and links for the Advanced page (docs/UI_API.md).

Prometheus, Loki and Grafana are optional (`llmops up --advanced`). A component that is not
configured is "not_configured"; one that does not answer is "not_running"; one that answers
with an error is "down". Results are cached briefly so the page never hammers the tools.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import httpx
from fastapi import APIRouter, Request, Response
from sqlalchemy import text

import llmops_toolkit
from llmops_server.api_ui.models import ErrorResponse, _Model

CACHE_S = 10.0
TIMEOUT_S = 1.5
HEALTH = {"loki": "/ready", "prometheus": "/-/healthy", "grafana": "/api/health"}

router = APIRouter(prefix="/api/v1", responses={"default": {"model": ErrorResponse}})


class Component(_Model):
    name: Literal["database", "loki", "prometheus", "grafana"]
    state: Literal["ok", "down", "not_running", "not_configured"]
    optional: bool  # an advanced tool: the product works without it
    detail: str | None = None  # technical reason, shown under "Details"


class AdvancedLink(_Model):
    kind: Literal["grafana", "metrics", "api_docs"]
    url: str


class Advanced(_Model):
    version: str
    server_url: str
    components: list[Component]
    links: list[AdvancedLink]  # Grafana only while it is reachable


def _database(engine) -> Component:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return Component(name="database", state="ok", optional=False)
    except Exception as exc:  # noqa: BLE001 - reported, never raised
        return Component(name="database", state="down", optional=False, detail=type(exc).__name__)


def _tool(name: str, base: str) -> Component:
    if not base:
        return Component(name=name, state="not_configured", optional=True)
    url = base.rstrip("/") + HEALTH[name]
    try:
        r = httpx.get(url, timeout=TIMEOUT_S)
    except httpx.TransportError as exc:
        return Component(name=name, state="not_running", optional=True, detail=type(exc).__name__)
    if r.status_code != 200:
        return Component(name=name, state="down", optional=True, detail=f"HTTP {r.status_code}")
    return Component(name=name, state="ok", optional=True)


def components(engine, settings) -> list[Component]:
    tools = {"loki": settings.loki_url, "prometheus": settings.prometheus_url}
    tools["grafana"] = settings.grafana_url
    with ThreadPoolExecutor(max_workers=3) as pool:
        checked = list(pool.map(lambda kv: _tool(*kv), tools.items()))
    return [_database(engine), *checked]


@router.get("/advanced", response_model=Advanced)
def advanced(request: Request, response: Response) -> Advanced:
    """Health of the database and the optional tools, and links for experts."""
    response.headers["Cache-Control"] = "no-store"
    state, settings = request.app.state, request.app.state.settings
    cached = getattr(state, "advanced_cache", None)
    now = time.monotonic()
    if cached is None or now - cached[0] > CACHE_S:
        cached = (now, components(state.engine, settings))
        state.advanced_cache = cached
    found = cached[1]
    base = str(request.base_url).rstrip("/")
    links = [
        AdvancedLink(kind="metrics", url=f"{base}/metrics"),
        AdvancedLink(kind="api_docs", url=f"{base}/docs"),
    ]
    grafana = next(c for c in found if c.name == "grafana")
    if grafana.state == "ok":
        public = settings.grafana_public_url or settings.grafana_url
        links.insert(0, AdvancedLink(kind="grafana", url=public.rstrip("/")))
    return Advanced(
        version=llmops_toolkit.__version__, server_url=base, components=found, links=links
    )
