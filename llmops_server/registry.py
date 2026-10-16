"""One module-level Prometheus registry plus label-cardinality helpers."""

from __future__ import annotations

import re
from collections import defaultdict

from prometheus_client import CollectorRegistry

REGISTRY = CollectorRegistry()

_HEX = "[0-9a-fA-F]"
_RAW_SEGMENT = re.compile(
    rf"^(\d+|{_HEX}{{16,}}|{_HEX}{{8}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{12}})$"
)
_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_EXEMPT = {"unknown", "other"}

_seen: dict[tuple[str, str], set[str]] = defaultdict(set)


def cap(service: str, dim: str, value: str, limit: int) -> str:
    """Return value, or 'other' once `limit` distinct values exist for (service, dim)."""
    if value in _EXEMPT:
        return value
    seen = _seen[(service, dim)]
    if value in seen:
        return value
    if len(seen) < limit:
        seen.add(value)
        return value
    return "other"


def clean_route(route: str) -> str:
    """Routes must be templates. A raw-looking path becomes 'unknown' (never a new label)."""
    if not route.startswith("/") or len(route) > 200 or "?" in route:
        return "unknown"
    if any(_RAW_SEGMENT.match(seg) for seg in route.split("/")):
        return "unknown"
    return route


def clean_method(method: str) -> str:
    m = method.upper()
    return m if m in _METHODS else "OTHER"


def status_class(status: int) -> str:
    return f"{status // 100}xx" if 2 <= status // 100 <= 5 else "other"
