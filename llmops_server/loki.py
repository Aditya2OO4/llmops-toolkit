"""Push log events to Loki. Labels: service, env, level only; trace_id lives in the line."""

from __future__ import annotations

import json

import httpx

from llmops_server.schemas import LogEvent
from llmops_server.worker import BatchWorker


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

    def __init__(
        self, url: str, max_queue: int = 20_000, client: httpx.Client | None = None
    ) -> None:
        super().__init__(max_queue=max_queue, batch_size=500, flush_s=1.0)
        self.url = url.rstrip("/")
        self.enabled = bool(self.url)
        self._client = client or httpx.Client(timeout=10)

    def submit(self, item: LogEvent) -> bool:  # type: ignore[override]
        return super().submit(item) if self.enabled else True

    def process(self, batch: list[LogEvent]) -> None:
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
        resp = self._client.post(f"{self.url}/loki/api/v1/push", json=body)
        resp.raise_for_status()
