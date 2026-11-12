"""`span()` context manager: opens a child of the current span (or a new trace)."""

from __future__ import annotations

import time
from typing import Any

from llmops_toolkit import _runtime, codeloc, context


class Span:
    def __init__(self, name: str, kind: str, attrs: dict[str, Any] | None) -> None:
        self.name = str(name)[:200] or "span"
        self.kind = kind if kind in _runtime.SPAN_KINDS else "internal"
        try:
            self.attrs: dict[str, Any] = dict(attrs or {})
        except Exception:  # noqa: BLE001 - attrs that are not a mapping must not raise in the caller
            self.attrs = {}
        self.trace_id = ""
        self.span_id = ""
        self.parent_id: str | None = None
        self.status_error = False  # set by instrumentors (e.g. HTTP 5xx) without an exception
        self._tokens: context.Tokens | None = None
        self._start_ts = 0.0
        self._t0 = 0.0

    def set(self, key: str, value: Any) -> None:
        self.attrs[key] = value

    def __enter__(self) -> Span:
        try:
            trace_id, parent = context.current()
            self.trace_id = trace_id or context.new_trace_id()
            self.parent_id = parent if trace_id else None
            self.span_id = context.new_span_id()
            self._tokens = context.attach(self.trace_id, self.span_id)
            self._start_ts, self._t0 = time.time(), time.perf_counter()
        except Exception:  # noqa: BLE001 - never raise into the host app
            self._tokens = None
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        duration_ms = (time.perf_counter() - self._t0) * 1000
        if self._tokens is not None:
            try:
                context.detach(self._tokens)
            except Exception:  # noqa: BLE001 - e.g. exited in a different context
                pass
            try:
                if exc_type is not None:
                    self.attrs.setdefault("error.type", exc_type.__name__)
                _runtime.emit(
                    {
                        "type": "span",
                        "trace_id": self.trace_id,
                        "span_id": self.span_id,
                        "parent_id": self.parent_id,
                        "name": self.name,
                        "kind": self.kind,
                        "start_ts": self._start_ts,
                        "duration_ms": duration_ms,
                        "status": "error" if exc_type is not None or self.status_error else "ok",
                        "attrs": _runtime.sanitize_attrs(self.attrs),
                    }
                )
            except Exception:  # noqa: BLE001
                pass
        return False  # never swallow the host app's exception


def span(name: str, *, kind: str = "internal", attrs: dict[str, Any] | None = None) -> Span:
    """Time a block of code: `with lo.span("retrieve_docs"): ...`"""
    return Span(name, kind, codeloc.merge(attrs, codeloc.caller_attrs(1)))


class LeafSpan:
    """A span with no children (DB statement, outgoing HTTP call).

    It never touches the context, so a missed end() cannot leave a dangling parent behind.
    Inactive (and free) unless a trace is already running.
    """

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.trace_id, self.parent_id = context.current()
        self.active = self.trace_id is not None and _runtime.get() is not None
        self.span_id = context.new_span_id() if self.active else ""  # known up front: propagation
        self._start_ts = time.time()
        self._t0 = time.perf_counter()

    def end(self, name: str, status: str = "ok", attrs: dict[str, Any] | None = None) -> None:
        if not self.active:
            return
        self.active = False
        try:
            _runtime.emit(
                {
                    "type": "span",
                    "trace_id": self.trace_id,
                    "span_id": self.span_id,
                    "parent_id": self.parent_id,
                    "name": str(name)[:200] or "span",
                    "kind": self.kind,
                    "start_ts": self._start_ts,
                    "duration_ms": (time.perf_counter() - self._t0) * 1000,
                    "status": status,
                    "attrs": _runtime.sanitize_attrs(attrs),
                }
            )
        except Exception:  # noqa: BLE001
            pass
