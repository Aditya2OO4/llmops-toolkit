"""Push log events to Loki. Labels: service, env, level only; trace_id lives in the line."""

from __future__ import annotations

import json
import logging
import time

import httpx

from llmops_server.schemas import LogEvent
from llmops_server.worker import BatchWorker

log = logging.getLogger(__name__)
PAUSE_S = 60.0  # Loki not running (core mode): drop pushes this long before trying again


def format_line(e: LogEvent) -> str:
    return json.dumps(
        {
            "trace_id": e.trace_id,
            "span_id": e.span_id,
            "logger": e.logger,
            "msg": e.msg,
            "fields": e.fields,
        },
        separators=(",", ":"),
    )


class LokiClient(BatchWorker):
    name = "loki-push"
    attempts = (
        2  # an HTTP error from Loki is not worth three slow tries: its lines are in PostgreSQL
    )

    def __init__(
        self,
        url: str,
        max_queue: int = 20_000,
        client: httpx.Client | None = None,
        max_bytes: int = 0,
    ) -> None:
        super().__init__(max_queue=max_queue, batch_size=500, flush_s=1.0, max_bytes=max_bytes)
        self.url = url.rstrip("/")
        self.enabled = bool(self.url)
        self._client = client or httpx.Client(timeout=10)
        self.paused_until = 0.0  # logs are also copied to PostgreSQL, so nothing is lost for the UI

    def submit(self, item: LogEvent) -> bool:  # type: ignore[override]
        return super().submit(item) if self.enabled else True

    def process(self, batch: list[LogEvent]) -> None:
        if time.monotonic() < self.paused_until:
            return
        streams: dict[tuple[str, str, str], list[list[str]]] = {}
        for e in sorted(batch, key=lambda ev: ev.ts):
            key = (e.service, e.env, e.level)
            streams.setdefault(key, []).append([str(int(e.ts * 1e9)), format_line(e)])
        body = {
            "streams": [
                {"stream": {"service": s, "env": env, "level": lvl}, "values": values}
                for (s, env, lvl), values in streams.items()
            ]
        }
        try:
            resp = self._client.post(f"{self.url}/loki/api/v1/push", json=body)
        except httpx.TransportError as exc:  # not running or unreachable: no retries, no log spam
            if not self.paused_until:
                log.info("Loki at %s is not reachable (%s); pausing pushes", self.url, exc)
            self.paused_until = time.monotonic() + PAUSE_S
            return
        if self.paused_until:
            log.info("Loki at %s is reachable again", self.url)
            self.paused_until = 0.0
        resp.raise_for_status()
