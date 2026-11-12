"""Outgoing httpx calls become `http_client` leaf spans (only inside an active trace).

The SDK's own ingest requests are skipped. The trace header is injected ONLY for hosts listed
in LLMOPS_PROPAGATE_HOSTS (your own services, e.g. "jobboard,api.internal:8080"), so trace ids
never leak to third-party APIs (LLM providers etc.). The called service, if instrumented,
continues the trace with the client span as parent.
"""

from __future__ import annotations

import functools
from typing import Any

import httpx

from llmops_toolkit import context, redact
from llmops_toolkit.spans import LeafSpan

_patched = False


def _is_sdk_request(request: httpx.Request) -> bool:
    return "x-llmops-sdk" in request.headers


_hosts_cache: tuple[str, frozenset[str]] = ("", frozenset())


def _propagate(leaf: LeafSpan, request: httpx.Request) -> None:
    """Add the trace header if the target host (or host:port) is opted in. Never raises."""
    global _hosts_cache
    try:
        from llmops_toolkit import get_settings

        raw = get_settings().propagate_hosts
        if not raw:
            return
        if raw != _hosts_cache[0]:
            _hosts_cache = (raw, frozenset(h.strip().lower() for h in raw.split(",") if h.strip()))
        url = request.url
        host = (url.host or "").lower()
        if host in _hosts_cache[1] or f"{host}:{url.port}" in _hosts_cache[1]:
            request.headers[context.HEADER] = f"{leaf.trace_id}-{leaf.span_id}"
    except Exception:  # noqa: BLE001
        pass


def _end(
    leaf: LeafSpan, request: httpx.Request, status: int | None, exc: BaseException | None
) -> None:
    try:
        url = request.url
        path = redact.mask_path(url.path)  # some APIs carry a token in the path
        clean = f"{url.scheme}://{url.host}{':' + str(url.port) if url.port else ''}{path}"
        attrs: dict[str, Any] = {"http.method": request.method, "http.url": clean}
        if status is not None:
            attrs["http.status"] = status
        if exc is not None:
            attrs["error.type"] = type(exc).__name__
        failed = exc is not None or (status is not None and status >= 500)
        leaf.end(f"{request.method} {url.host}", "error" if failed else "ok", attrs)
    except Exception:  # noqa: BLE001
        pass


def instrument() -> None:
    global _patched
    if _patched:
        return
    _patched = True
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send

    @functools.wraps(sync_send)
    def send(self: httpx.Client, request: httpx.Request, *args: Any, **kwargs: Any):
        leaf = LeafSpan("http_client")
        if not leaf.active or _is_sdk_request(request):
            return sync_send(self, request, *args, **kwargs)
        _propagate(leaf, request)
        try:
            response = sync_send(self, request, *args, **kwargs)
        except BaseException as exc:
            _end(leaf, request, None, exc)
            raise
        _end(leaf, request, response.status_code, None)
        return response

    @functools.wraps(async_send)
    async def asend(self: httpx.AsyncClient, request: httpx.Request, *args: Any, **kwargs: Any):
        leaf = LeafSpan("http_client")
        if not leaf.active or _is_sdk_request(request):
            return await async_send(self, request, *args, **kwargs)
        _propagate(leaf, request)
        try:
            response = await async_send(self, request, *args, **kwargs)
        except BaseException as exc:
            _end(leaf, request, None, exc)
            raise
        _end(leaf, request, response.status_code, None)
        return response

    httpx.Client.send = send  # type: ignore[method-assign]
    httpx.AsyncClient.send = asend  # type: ignore[method-assign]
