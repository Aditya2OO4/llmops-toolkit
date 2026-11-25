"""Step identity (docs/APP_MAP.md section 2.4): one pure function from a span row to a step."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from llmops_server.registry import clean_method, clean_route

MAX_STEPS_PER_APP = 150
OTHER = "other"
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class Step:
    kind: str
    key: str
    title: str
    detail: str | None = None
    label: str | None = None
    function: str | None = None
    file: str | None = None
    line: int | None = None

    @property
    def step_id(self) -> str:
        return step_id(self.kind, self.key)


def step_id(kind: str, key: str) -> str:
    """`st_` + the first 12 hex characters of sha1(kind + newline + key)."""
    return "st_" + hashlib.sha1(f"{kind}\n{key}".encode(), usedforsecurity=False).hexdigest()[:12]


def collapse_digits(name: str) -> str:
    """`user 123` and `user 456` are one step: names that differ only by digits are merged."""
    return _DIGITS.sub("#", name)[:200]


def is_publish(row: dict[str, Any]) -> bool:
    """A `publish X` span maps to the step of task X: it adds an arrow but no timing of its own."""
    return row["kind"] == "task" and str(row["name"]).startswith("publish ")


def skipped(row: dict[str, Any]) -> bool:
    """Evaluation runs are tests of the app, not the running app."""
    return "eval.run_id" in (row.get("attrs") or {})


def _text(value: Any, limit: int) -> str | None:
    return str(value)[:limit] if isinstance(value, str) and value else None


def step_for_span(row: dict[str, Any]) -> Step | None:
    """The step a span belongs to, or None for spans that are left out of the map."""
    if skipped(row):
        return None
    kind, name = row["kind"], str(row["name"])
    attrs = row.get("attrs") or {}
    label = _text(attrs.get("step.label"), 80)
    line = attrs.get("code.line")
    where = {
        "function": _text(attrs.get("code.function"), 200),
        "file": _text(attrs.get("code.file"), 200),
        "line": line
        if isinstance(line, int) and not isinstance(line, bool) and line >= 1
        else None,
        "label": label,
    }
    if kind == "http_server":
        method = clean_method(str(attrs.get("http.method") or name.split(" ", 1)[0]))
        route = clean_route(str(attrs.get("http.route") or (name.split(" ", 1) + [""])[1]))
        key = f"{method} {route}"
        return Step(kind, key, label or key, **where)
    if kind == "task":
        task = _text(attrs.get("celery.task"), 200) or re.sub(r"^(task|publish) ", "", name)[:200]
        return Step(kind, task, label or task, **where)
    if kind == "llm":
        function = where["function"]
        model, provider = _text(attrs.get("llm.model"), 100), _text(attrs.get("llm.provider"), 100)
        if function:
            plain = function.rsplit(".", 1)[-1]
            return Step(kind, function, label or plain, detail=model, **where)
        key = f"{provider or 'unknown'}/{model or 'unknown'}"
        return Step(kind, key, label or model or key, detail=provider, **where)
    if kind == "http_client":
        host = (name.split(" ", 1) + [""])[1] or name
        return Step(kind, host[:200], label or host[:200], **where)
    key = collapse_digits(name)  # db, redis, internal: the name as written
    return Step(kind, key, label or key, **where)


class StepCap:
    """At most MAX_STEPS_PER_APP steps per app and environment; the rest become one `other` step
    per kind (the same idea as the 200-route cap). `load(service, env)` returns stored step ids so
    the choice survives restarts."""

    def __init__(self, load: Callable[[str, str], Iterable[str]] | None = None) -> None:
        self._load = load
        self._seen: dict[tuple[str, str], set[str]] = {}

    def __call__(self, service: str, env: str, step: Step) -> Step:
        if step.key == OTHER:
            return step
        seen = self._seen.get((service, env))
        if seen is None:
            stored = self._load(service, env) if self._load else ()
            seen = self._seen[(service, env)] = set(stored)
        if step.step_id in seen:
            return step
        if len(seen) < MAX_STEPS_PER_APP:
            seen.add(step.step_id)
            return step
        return Step(step.kind, OTHER, "Other steps")
