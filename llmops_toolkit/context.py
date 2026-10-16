"""Trace context held in contextvars (survives asyncio tasks) and the propagation header."""

from __future__ import annotations

import os
import re
from contextvars import ContextVar, Token

HEADER = "x-llmops-trace"

_trace_id: ContextVar[str | None] = ContextVar("llmops_trace_id", default=None)
_span_id: ContextVar[str | None] = ContextVar("llmops_span_id", default=None)
_HEADER_RE = re.compile(r"^([0-9a-f]{32})-([0-9a-f]{16})$")

Tokens = tuple[Token, Token]


def new_trace_id() -> str:
    return os.urandom(16).hex()


def new_span_id() -> str:
    return os.urandom(8).hex()


def current() -> tuple[str | None, str | None]:
    """(trace_id, span_id) of the active span, or (None, None)."""
    return _trace_id.get(), _span_id.get()


def attach(trace_id: str, span_id: str) -> Tokens:
    return _trace_id.set(trace_id), _span_id.set(span_id)


def detach(tokens: Tokens) -> None:
    _trace_id.reset(tokens[0])
    _span_id.reset(tokens[1])


def format_header() -> str | None:
    trace_id, span_id = current()
    return f"{trace_id}-{span_id}" if trace_id and span_id else None


def parse_header(value: str | None) -> tuple[str, str] | None:
    m = _HEADER_RE.match(value.strip().lower()) if value else None
    return (m.group(1), m.group(2)) if m else None
