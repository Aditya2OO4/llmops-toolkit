"""Serve the built UI at `/` with a single-page-app fallback that never shadows existing routes.

The UI only answers requests that would otherwise be a 404, and never under the paths below, so
every route that existed before the UI (ingest, metrics, the trace page, API docs) behaves exactly
as it did. Without a UI build (`index.html` missing) `/` stays a 404, as before.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from starlette.exceptions import HTTPException

from llmops_server.api_ui.router import api_error

log = logging.getLogger("llmops_server")

EXCLUDED = (
    "/v1",
    "/api",
    "/guard.js",
    "/metrics",
    "/healthz",
    "/ui",
    "/docs",
    "/redoc",
    "/openapi.json",
)
DEFAULT_DIR = Path(__file__).resolve().parent.parent / "static"
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; object-src 'none'; "
    "base-uri 'self'; frame-ancestors 'none'"
)


def excluded(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in EXCLUDED)


def _file(ui_dir: Path, path: str) -> Path | None:
    """A real file inside ui_dir for this URL path, or None (no path traversal)."""
    rel = path.lstrip("/")
    if not rel:
        return None
    try:
        candidate = (ui_dir / rel).resolve()
        if ui_dir in candidate.parents and candidate.is_file():
            return candidate
    except (ValueError, OSError):  # a NUL byte or a character the file system refuses
        return None
    return None


def ui_response(ui_dir: Path, request: Request) -> Response | None:
    if request.method not in ("GET", "HEAD") or excluded(request.url.path):
        return None
    index = ui_dir / "index.html"
    if not index.is_file():
        return None
    found = _file(ui_dir, request.url.path)
    if found is not None:
        immutable = "/assets/" in request.url.path  # hashed file names from the Vite build
        cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
        return FileResponse(found, headers={"Cache-Control": cache})
    headers = {"Cache-Control": "no-cache", "Content-Security-Policy": CSP}
    return FileResponse(index, media_type="text/html", headers=headers)


def install(app: FastAPI, ui_dir: Path) -> None:
    ui_dir = ui_dir.resolve()
    if not (ui_dir / "index.html").is_file():
        log.warning(
            "Product UI not found (%s has no index.html): / will answer 404. Install the release "
            "wheel from the README, or set LLMOPS_UI_DIR to a built UI (cd ui && npm run build).",
            ui_dir,
        )

    async def on_http_error(request: Request, exc: HTTPException) -> Response:
        handled = api_error(request, exc)
        if handled is not None:
            return handled
        if exc.status_code == 404:
            ui = ui_response(ui_dir, request)
            if ui is not None:
                return ui
        return await http_exception_handler(request, exc)

    async def on_validation_error(request: Request, exc: RequestValidationError) -> Response:
        handled = api_error(request, exc)
        if handled is not None:
            return handled
        return await request_validation_exception_handler(request, exc)

    app.add_exception_handler(HTTPException, on_http_error)
    app.add_exception_handler(RequestValidationError, on_validation_error)
