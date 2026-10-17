"""GET /v1/services: which service/env pairs have sent events since the server started.

Used by `llmops doctor` ("are events arriving?"). In memory, capped, API key required.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable

from fastapi import APIRouter, HTTPException, Request

from llmops_server.auth import check_api_key
from llmops_server.schemas import Event

MAX_PAIRS = 1000  # beyond this, new pairs are not tracked (cardinality guard)

router = APIRouter()


class ServiceTracker:
    def __init__(self, max_pairs: int = MAX_PAIRS) -> None:
        self.max_pairs = max_pairs
        self._lock = threading.Lock()
        self._seen: dict[tuple[str, str], dict] = {}

    def record(self, events: Iterable[Event]) -> None:
        now = time.time()
        with self._lock:
            for e in events:
                key = (e.service, e.env)
                entry = self._seen.get(key)
                if entry is None:
                    if len(self._seen) >= self.max_pairs:
                        continue
                    entry = self._seen[key] = {"first_seen": now, "events": {}}
                entry["last_seen"] = now
                entry["events"][e.type] = entry["events"].get(e.type, 0) + 1

    def snapshot(self) -> list[dict]:
        with self._lock:
            rows = [
                {"service": s, "env": env, **{**v, "events": dict(v["events"])}}
                for (s, env), v in self._seen.items()
            ]
        return sorted(rows, key=lambda r: r["last_seen"], reverse=True)


@router.get("/v1/services")
def services(request: Request) -> dict:
    state = request.app.state
    if not check_api_key(request.headers.get("authorization"), state.settings.api_key):
        raise HTTPException(401, "missing or wrong API key")
    return {"since": state.started_at, "now": time.time(), "services": state.services.snapshot()}
