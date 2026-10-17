"""Stream proxies for `track_llm`: iterate exactly like the provider stream, record TTFT and
usage, and finish the call (one event) when the stream ends, is closed, fails or is dropped."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any

from llmops_toolkit import get_settings
from llmops_toolkit.instrumentation.llm_usage import classify_error, extract_text, extract_usage

if TYPE_CHECKING:
    from llmops_toolkit.instrumentation.llm import _Call

_CLOSED = (GeneratorExit, asyncio.CancelledError)
MAX_TEXT = 4096


class _StreamTracker:
    """Proxy around a provider stream (sync or async). Iterates exactly like the original."""

    def __init__(self, inner: Any, call: _Call) -> None:
        self._inner, self._call = inner, call
        self._usage: tuple[int, int] | None = None
        self._first_chunk: float | None = None
        self._first_text: float | None = None
        self._parts: list[str] = []
        self._capture = bool(get_settings().capture_content) or call.sample

    def _observe(self, chunk: Any) -> None:
        try:
            now = time.perf_counter()
            if self._first_chunk is None:
                self._first_chunk = now
            text = extract_text(chunk)
            if text:
                if self._first_text is None:
                    self._first_text = now
                if self._capture and sum(map(len, self._parts)) < MAX_TEXT:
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
