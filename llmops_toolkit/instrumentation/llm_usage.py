"""Read token usage / text out of provider responses, and classify LLM errors.

Works on dicts and on SDK objects (attribute access). Shapes covered: OpenAI-compatible
(OpenAI, Groq, ...), Anthropic, and Gemini.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

_USAGE_HOLDERS = ("usage", "usage_metadata", "usageMetadata")
_IN = ("prompt_tokens", "input_tokens", "prompt_token_count", "promptTokenCount")
_OUT = ("completion_tokens", "output_tokens", "candidates_token_count", "candidatesTokenCount")


def _get(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _int(obj: Any, names: tuple[str, ...]) -> int | None:
    for name in names:
        val = _get(obj, name)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
    return None


def extract_usage(obj: Any) -> tuple[int, int] | None:
    """(input_tokens, output_tokens) if the object carries usage, else None."""
    for holder in _USAGE_HOLDERS:
        usage = _get(obj, holder)
        if usage is not None:
            tokens_in, tokens_out = _int(usage, _IN), _int(usage, _OUT)
            if tokens_in is not None or tokens_out is not None:
                return tokens_in or 0, tokens_out or 0
    groq = _get(obj, "x_groq")  # Groq reports usage of streams here
    return extract_usage(groq) if groq is not None else None


def extract_text(obj: Any) -> str | None:
    """Generated text of a response or a stream chunk (first choice), if any."""
    choices = _get(obj, "choices")
    if isinstance(choices, (list, tuple)) and choices:
        first = choices[0]
        for part in ("message", "delta"):
            content = _get(_get(first, part), "content")
            if isinstance(content, str):
                return content
    text = _get(obj, "text")
    return text if isinstance(text, str) else None


def classify_error(exc: BaseException) -> str:
    """Map an exception to the contract's error values without importing any provider SDK."""
    names = " ".join(c.__name__ for c in type(exc).__mro__)
    status = _get(exc, "status_code") or _get(_get(exc, "response"), "status_code")
    if status == 429 or "RateLimit" in names:
        return "rate_limit"
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "Timeout" in names:
        return "timeout"
    if isinstance(exc, json.JSONDecodeError) or "JSONDecode" in names:
        return "bad_json"
    return "other"
