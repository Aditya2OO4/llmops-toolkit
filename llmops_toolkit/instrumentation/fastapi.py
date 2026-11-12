"""`instrument_fastapi(app)`: pure-ASGI middleware that records one http_server span per request.

Pure ASGI (not BaseHTTPMiddleware) so contextvars set here are visible to the endpoint, to
log records and to child spans. Nothing in here may break a request: all SDK work is guarded.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from llmops_toolkit import _runtime, codeloc, context, online
from llmops_toolkit.instrumentation.client_id import client_attrs
from llmops_toolkit.spans import Span

log = logging.getLogger("llmops_toolkit")
DEFAULT_EXCLUDE = ("/healthz", "/health", "/metrics")
_HEADER = context.HEADER.encode()


def _incoming_trace(scope: dict[str, Any]) -> tuple[str, str] | None:
    for name, value in scope.get("headers") or []:
        if name == _HEADER:
            return context.parse_header(value.decode("latin-1"))
    return None


def _route_template(scope: dict[str, Any]) -> str:
    route = scope.get("route")
    path = getattr(route, "path_format", None) or getattr(route, "path", None)
    return path if isinstance(path, str) and path else "unknown"


def _setting(name: str) -> bool:
    rt = _runtime.get()
    return True if rt is None else bool(getattr(rt.settings, name, True))


def _guard_salt() -> str | None:
    """The salt for visitor ids, or None when Guard ids are off."""
    rt = _runtime.get()
    if rt is None:
        return ""
    return rt.settings.guard_salt if rt.settings.guard_client_id else None


class _Request:
    """SDK-side state for one request. begin()/finish() never raise."""

    def __init__(self, scope: dict[str, Any]) -> None:
        self.span: Span | None = None
        self._remote: context.Tokens | None = None
        try:
            remote = _incoming_trace(scope) if _setting("accept_trace_header") else None
            if remote:
                self._remote = context.attach(*remote)  # continue the caller's trace
            self.span = Span(scope.get("method", "GET"), "http_server", None).__enter__()
        except Exception:  # noqa: BLE001
            self.span = None

    def trace_header(self) -> bytes | None:
        sp = self.span
        return f"{sp.trace_id}-{sp.span_id}".encode() if sp and sp.span_id else None

    def finish(self, scope: dict[str, Any], status: int, exc: BaseException | None) -> None:
        try:
            sp = self.span
            if sp is None:
                return
            method = scope.get("method", "GET")
            route = _route_template(scope)
            sp.name = f"{method} {route}"[:200]
            endpoint = getattr(scope.get("route"), "endpoint", None)
            sp.attrs = codeloc.merge(
                sp.attrs, codeloc.function_attrs(endpoint)
            )  # reserved keys first
            sp.attrs.update({"http.route": route, "http.method": method, "http.status": status})
            salt = _guard_salt()
            if salt is not None:
                sp.attrs.update(client_attrs(scope, salt))
            sp.status_error = status >= 500
            sp.__exit__(type(exc) if exc else None, exc, None)
        except Exception:  # noqa: BLE001
            pass
        finally:
            if self._remote is not None:
                try:
                    context.detach(self._remote)
                except Exception:  # noqa: BLE001
                    pass


class LlmopsMiddleware:
    def __init__(self, app: Any, exclude_paths: Iterable[str] = DEFAULT_EXCLUDE) -> None:
        self.app = app
        self.exclude = frozenset(exclude_paths)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("path") in self.exclude or _runtime.get() is None:
            await self.app(scope, receive, send)
            return
        req = _Request(scope)
        status = 500  # what the client sees if the app raises before responding
        header = req.trace_header() if _setting("echo_trace_header") else None

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                if header:
                    headers = [*message.get("headers", []), (_HEADER, header)]
                    message = {**message, "headers": headers}
            await send(message)

        exc: BaseException | None = None
        online.in_flight.enter()  # online eval waits for idle before scoring
        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException as e:
            exc = e
            raise
        finally:
            online.in_flight.exit()
            req.finish(scope, status, exc)


_salt_warned = False


def _warn_without_salt() -> None:
    """Visitor ids need one salt shared by every worker, or each worker numbers visitors itself."""
    global _salt_warned
    rt = _runtime.get()
    if _salt_warned or rt is None or not rt.settings.guard_client_id or rt.settings.guard_salt:
        return
    _salt_warned = True
    log.warning(
        "llmops: LLMOPS_GUARD_SALT is not set, so visitor ids differ per worker and per restart; "
        "set it to any secret string (the same in every worker) or LLMOPS_GUARD_CLIENT_ID=false"
    )


def instrument_fastapi(app: Any, exclude_paths: Iterable[str] = DEFAULT_EXCLUDE) -> None:
    """Add request spans to a FastAPI/Starlette app. Never raises; safe to call twice."""
    try:
        if getattr(app.state, "_llmops_instrumented", False):
            return
        app.add_middleware(LlmopsMiddleware, exclude_paths=tuple(exclude_paths))
        app.state._llmops_instrumented = True
        _warn_without_salt()
    except Exception as exc:  # noqa: BLE001 - FR1
        try:
            log.warning("llmops: could not instrument app (%s)", exc)
        except Exception:  # noqa: BLE001
            pass
