"""`@track_llm(provider, model, prompt_version)`: one `llm` event + one child `llm` span per call.

Works on sync and async functions, and on functions that return (or are) streams: the event is
emitted when the stream ends, is closed, or fails. TTFT is the time to the first content chunk.
Nothing here may break the host app: SDK work is guarded, the function's own exceptions and
return values pass through untouched.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from llmops_toolkit import _runtime, codeloc, context, get_settings, online, pricing
from llmops_toolkit.instrumentation.llm_stream import _AsyncStream, _SyncStream
from llmops_toolkit.instrumentation.llm_usage import classify_error, extract_text, extract_usage

log = logging.getLogger("llmops_toolkit")
_warned: set[str] = set()


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(msg)


def _question(args: tuple, kwargs: dict) -> str:
    """The user's text for online evaluators: the last user message, a prompt, or a str arg."""
    messages = kwargs.get("messages")
    if messages is None:
        messages = next((a for a in args if isinstance(a, list)), None)
    if messages is None:  # a whole request body, e.g. a raw httpx client posting json=payload
        bodies = (*args, *kwargs.values())
        body = next((a for a in bodies if isinstance(a, dict) and "messages" in a), None)
        messages = body["messages"] if body else None
    if isinstance(messages, list):
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role", "user") == "user":
                content = m.get("content")
                if isinstance(content, list):  # multi-part content
                    content = " ".join(
                        str(p.get("text", "")) for p in content if isinstance(p, dict)
                    )
                return str(content or "")[:4096]
    prompt = kwargs.get("prompt")
    if prompt is None:
        prompt = next((a for a in args if isinstance(a, str)), "")
    return str(prompt)[:4096]


def _prompt_text(args: tuple, kwargs: dict) -> str | None:
    src = kwargs.get("messages") or kwargs.get("prompt")
    if src is None:
        src = next((a for a in args if isinstance(a, (str, list, dict))), None)
    return None if src is None else json.dumps(src, default=str)[:4096]


class _Call:
    def __init__(
        self,
        provider: str,
        model: str,
        version: str | None,
        prompt: str | None,
        loc: dict[str, Any] | None = None,
    ) -> None:
        self.loc = loc or {}  # code.* attrs of the decorated function
        trace_id, parent = context.current()
        self.trace_id = trace_id or context.new_trace_id()
        self.parent_id = parent if trace_id else None
        self.span_id = context.new_span_id()
        self.provider, self.model, self.version, self.prompt = provider, model, version, prompt
        self.start_ts, self.t0 = time.time(), time.perf_counter()
        self.done = False
        self._tokens: context.Tokens | None = None
        self.sample = False  # picked for online eval (decided before the call runs)
        self.question = ""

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
            **self.loc,  # reserved keys first: the server keeps the first 32 attrs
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
        ):  # contract: opt-in only (sanitised to 1 KB, docs/EVENT_CONTRACT.md)
            attrs["llm.prompt"] = _runtime.redact_content(self.prompt or "")
            attrs["llm.response"] = _runtime.redact_content(response or "")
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
        if self.sample and error is None and response:
            online.submit(
                online.Job(
                    self.trace_id,
                    self.span_id,
                    _runtime.redact_content(self.question, None),  # the judge may be a 3rd party
                    _runtime.redact_content(response, None),
                    self.version,
                    latency_ms / 1000,
                )
            )


def _begin(
    provider: str,
    model: str,
    version: str | None,
    args: tuple,
    kwargs: dict,
    loc: codeloc.Lazy | None = None,
) -> _Call | None:
    try:
        capture = get_settings().capture_content
        prompt = _prompt_text(args, kwargs) if capture else None
        call = _Call(provider, model, version, prompt, loc.attrs() if loc else None)
        if online.should_sample():
            call.sample, call.question = True, _question(args, kwargs)
            if not call.question:
                _warn_once(
                    "no-question",
                    "llmops: online eval found no user message in this call's arguments "
                    "(pass messages=..., a list of messages, or a request dict with 'messages'); "
                    "evaluators that need the question skip it",
                )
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
        text = extract_text(result) if get_settings().capture_content or call.sample else None
        call.finish(extract_usage(result), None, False, None, text)
    except Exception:  # noqa: BLE001
        pass
    return result


def track_llm(
    provider: str, model: str, prompt_version: str | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Record tokens, cost, latency, TTFT (streams) and errors of every call to the function."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        where = codeloc.Lazy(fn)  # worked out on the first call, once the project root is known
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def awrapper(*args: Any, **kwargs: Any) -> Any:
                call = _begin(provider, model, prompt_version, args, kwargs, where)
                try:
                    result = await fn(*args, **kwargs)
                except BaseException as exc:
                    _failed(call, exc)
                    raise
                return _succeeded(call, result)

            return awrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            call = _begin(provider, model, prompt_version, args, kwargs, where)
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:
                _failed(call, exc)
                raise
            return _succeeded(call, result)

        return wrapper

    return decorator
