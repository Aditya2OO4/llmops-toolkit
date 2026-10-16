"""`@track_llm(provider, model, prompt_version)`: one `llm` event + one child `llm` span per call.

Works on sync and async functions, and on functions that return (or are) streams: the event is
emitted when the stream ends, is closed, or fails. TTFT is the time to the first content chunk.
Nothing here may break the host app: SDK work is guarded, the function's own exceptions and
return values pass through untouched.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from llmops_toolkit import _runtime, context, get_settings, pricing
from llmops_toolkit.instrumentation.llm_usage import classify_error, extract_text, extract_usage

log = logging.getLogger("llmops_toolkit")
_warned: set[str] = set()
_CLOSED = (GeneratorExit, asyncio.CancelledError)


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(msg)


def _prompt_text(args: tuple, kwargs: dict) -> str | None:
    src = kwargs.get("messages") or kwargs.get("prompt")
    if src is None:
        src = next((a for a in args if isinstance(a, (str, list, dict))), None)
    return None if src is None else json.dumps(src, default=str)[:4096]


class _Call:
    def __init__(self, provider: str, model: str, version: str | None, prompt: str | None) -> None:
        trace_id, parent = context.current()
        self.trace_id = trace_id or context.new_trace_id()
        self.parent_id = parent if trace_id else None
        self.span_id = context.new_span_id()
        self.provider, self.model, self.version, self.prompt = provider, model, version, prompt
        self.start_ts, self.t0 = time.time(), time.perf_counter()
        self.done = False
        self._tokens: context.Tokens | None = None

    def attach(self) -> None:
        """Make this call the current span while the provider function runs, so the HTTP/DB
        spans it creates become its children. Detached again before a stream is consumed."""
        self._tokens = context.attach(self.trace_id, self.span_id)

    def detach(self) -> None:
        if self._tokens is not None:
            try:
                context.detach(self._tokens)
            except Exception:  # noqa: BLE001
                pass
            self._tokens = None

    def finish(
        self,
        usage: tuple[int, int] | None,
        error: str | None,
        streaming: bool,
        ttft_ms: float | None,
        response: str | None,
    ) -> None:
        if self.done:
            return
        self.done = True
        key = f"{self.provider}/{self.model}"
        latency_ms = (time.perf_counter() - self.t0) * 1000
        if usage is None and error is None:
            _warn_once(
                "usage:" + key,
                f"llmops: no token usage found in the {key} response; tokens and cost are recorded "
                'as 0 (OpenAI streams need stream_options={"include_usage": True})',
            )
        tokens_in, tokens_out = usage or (0, 0)
        cost = pricing.cost_usd(self.provider, self.model, tokens_in, tokens_out)
        attrs: dict[str, Any] = {
            "llm.provider": self.provider,
            "llm.model": self.model,
            "llm.input_tokens": tokens_in,
            "llm.output_tokens": tokens_out,
            "llm.cost_usd": cost,
            "llm.streaming": streaming,
        }
        if self.version:
            attrs["llm.prompt_version"] = self.version
        if error:
            attrs["error.type"] = error
        if (
            get_settings().capture_content
        ):  # contract: opt-in only (sanitised to 1 KB, see DECISIONS)
            attrs["llm.prompt"] = self.prompt or ""
            attrs["llm.response"] = response or ""
        _runtime.emit(
            {
                "type": "span",
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "parent_id": self.parent_id,
                "name": f"llm {key}"[:200],
                "kind": "llm",
                "start_ts": self.start_ts,
                "duration_ms": latency_ms,
                "status": "error" if error else "ok",
                "attrs": _runtime.sanitize_attrs(attrs),
            }
        )
        _runtime.emit(
            {
                "type": "llm",
                "ts": time.time(),
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "provider": self.provider[:100],
                "model": self.model[:100],
                "prompt_version": self.version[:64] if self.version else None,
                "input_tokens": tokens_in,
                "output_tokens": tokens_out,
                "cost_usd": cost,
                "latency_ms": latency_ms,
                "ttft_ms": ttft_ms,
                "streaming": streaming,
                "error": error,
            }
        )


class _StreamTracker:
    """Proxy around a provider stream (sync or async). Iterates exactly like the original."""

    def __init__(self, inner: Any, call: _Call) -> None:
        self._inner, self._call = inner, call
        self._usage: tuple[int, int] | None = None
        self._first_chunk: float | None = None
        self._first_text: float | None = None
        self._parts: list[str] = []
        self._capture = bool(get_settings().capture_content)

    def _observe(self, chunk: Any) -> None:
        try:
            now = time.perf_counter()
            if self._first_chunk is None:
                self._first_chunk = now
            text = extract_text(chunk)
            if text:
                if self._first_text is None:
                    self._first_text = now
                if self._capture and sum(map(len, self._parts)) < 4096:
                    self._parts.append(text)
            self._usage = extract_usage(chunk) or self._usage
        except Exception:  # noqa: BLE001
            pass

    def _finish(self, exc: BaseException | None) -> None:
        try:
            if self._call.done:
                return
            error = None if exc is None or isinstance(exc, _CLOSED) else classify_error(exc)
            first = self._first_text if self._first_text is not None else self._first_chunk
            ttft = None if first is None else (first - self._call.t0) * 1000
            self._call.finish(self._usage, error, True, ttft, "".join(self._parts))
        except Exception:  # noqa: BLE001
            pass

    def __getattr__(self, name: str) -> Any:  # delegate everything else (e.g. .response)
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._inner, name)

    def __del__(self) -> None:  # a stream the caller abandoned without closing
        self._finish(None)


class _SyncStream(_StreamTracker):
    def __init__(self, inner: Any, call: _Call) -> None:
        super().__init__(inner, call)
        self._it = iter(inner)

    def __iter__(self) -> _SyncStream:
        return self

    def __next__(self) -> Any:
        try:
            chunk = next(self._it)
        except StopIteration:
            self._finish(None)
            raise
        except BaseException as exc:
            self._finish(exc)
            raise
        self._observe(chunk)
        return chunk

    def close(self) -> None:
        self._finish(None)
        if hasattr(self._inner, "close"):
            self._inner.close()

    def __enter__(self) -> _SyncStream:
        if hasattr(self._inner, "__enter__"):
            self._inner.__enter__()
        return self

    def __exit__(self, *exc_info: Any) -> Any:
        self._finish(exc_info[1])
        if hasattr(self._inner, "__exit__"):
            return self._inner.__exit__(*exc_info)
        return None


class _AsyncStream(_StreamTracker):
    def __init__(self, inner: Any, call: _Call) -> None:
        super().__init__(inner, call)
        self._it = inner.__aiter__()

    def __aiter__(self) -> _AsyncStream:
        return self

    async def __anext__(self) -> Any:
        try:
            chunk = await self._it.__anext__()
        except StopAsyncIteration:
            self._finish(None)
            raise
        except BaseException as exc:
            self._finish(exc)
            raise
        self._observe(chunk)
        return chunk

    async def aclose(self) -> None:
        self._finish(None)
        if hasattr(self._inner, "aclose"):
            await self._inner.aclose()

    async def __aenter__(self) -> _AsyncStream:
        if hasattr(self._inner, "__aenter__"):
            await self._inner.__aenter__()
        return self

    async def __aexit__(self, *exc_info: Any) -> Any:
        self._finish(exc_info[1])
        if hasattr(self._inner, "__aexit__"):
            return await self._inner.__aexit__(*exc_info)
        return None


def _begin(
    provider: str, model: str, version: str | None, args: tuple, kwargs: dict
) -> _Call | None:
    try:
        capture = get_settings().capture_content
        call = _Call(provider, model, version, _prompt_text(args, kwargs) if capture else None)
        call.attach()
        return call
    except Exception:  # noqa: BLE001
        return None


def _failed(call: _Call | None, exc: BaseException) -> None:
    if call is None:
        return
    try:
        call.detach()
        call.finish(None, classify_error(exc), False, None, None)
    except Exception:  # noqa: BLE001
        pass


def _succeeded(call: _Call | None, result: Any) -> Any:
    if call is None:
        return result
    try:
        call.detach()
        if hasattr(result, "__anext__"):
            return _AsyncStream(result, call)
        if hasattr(result, "__next__"):
            return _SyncStream(result, call)
        text = extract_text(result) if get_settings().capture_content else None
        call.finish(extract_usage(result), None, False, None, text)
    except Exception:  # noqa: BLE001
        pass
    return result


def track_llm(
    provider: str, model: str, prompt_version: str | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Record tokens, cost, latency, TTFT (streams) and errors of every call to the function."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if asyncio.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def awrapper(*args: Any, **kwargs: Any) -> Any:
                call = _begin(provider, model, prompt_version, args, kwargs)
                try:
                    result = await fn(*args, **kwargs)
                except BaseException as exc:
                    _failed(call, exc)
                    raise
                return _succeeded(call, result)

            return awrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            call = _begin(provider, model, prompt_version, args, kwargs)
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:
                _failed(call, exc)
                raise
            return _succeeded(call, result)

        return wrapper

    return decorator
