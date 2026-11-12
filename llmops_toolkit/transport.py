"""Background batching sender: gzip, retry with backoff on 429/5xx, drop on failure, never raise."""

from __future__ import annotations

import gzip
import json
import logging
import threading
import time
import uuid
from typing import Any

from llmops_toolkit.buffer import EventBuffer

log = logging.getLogger("llmops_toolkit")

MAX_BODY = 1_000_000  # server limit is 1 MB; split bigger batches
_warned: set[str] = set()


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(msg)


class Transport:
    def __init__(
        self,
        url: str,
        api_key: str,
        buffer: EventBuffer,
        *,
        client: Any = None,
        sdk_version: str = "0",
        flush_interval: float = 1.0,
        batch_size: int = 200,
        max_retries: int = 3,
        backoff: float = 0.5,
    ) -> None:
        self.endpoint = url.rstrip("/") + "/v1/ingest"
        self.api_key = api_key
        self.buffer = buffer
        self.flush_interval = flush_interval
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.backoff = backoff
        self.sent = 0
        self.failed = 0
        self._client = client
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
            "X-LLMOps-SDK": f"python/{sdk_version}",
        }
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._deadline: float | None = None
        self._thread = threading.Thread(target=self._run, name="llmops-transport", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def shutdown(self, timeout: float = 5.0, wait: bool = True) -> None:
        """Flush what is buffered (best effort, bounded by `timeout`), then stop.

        With `wait=False` the caller does not block: the sender thread finishes on its own."""
        self._deadline = time.monotonic() + timeout
        self._stop.set()
        self._wake.set()
        if wait and self._thread.is_alive():
            self._thread.join(timeout)

    # -- worker thread -----------------------------------------------------
    def _run(self) -> None:
        try:
            if self._client is None:
                import httpx  # lazy: keeps init() fast

                self._client = httpx.Client(timeout=httpx.Timeout(5.0, connect=2.0))
        except Exception:  # noqa: BLE001
            _warn_once("client", "llmops: could not create HTTP client; events will be dropped")
        while True:
            self._wake.wait(self.flush_interval)
            self._wake.clear()
            stopping = self._stop.is_set()
            try:
                while True:
                    batch = self.buffer.drain(self.batch_size)
                    if not batch:
                        break
                    self._send(batch)
            except Exception:  # noqa: BLE001 - the worker must never die or raise
                log.debug("llmops: transport error", exc_info=True)
            if stopping:
                return

    def _send(self, batch: list[dict[str, Any]]) -> None:
        raw = json.dumps(batch, separators=(",", ":"), default=str).encode()
        if len(raw) > MAX_BODY and len(batch) > 1:
            mid = len(batch) // 2
            self._send(batch[:mid])
            self._send(batch[mid:])
            return
        body = gzip.compress(raw)
        batch_id = uuid.uuid4().hex  # same id on every attempt: the server drops a stored resend
        for attempt in range(self.max_retries + 1):
            status = self._post(body, batch_id)
            if status is not None and 200 <= status < 300:
                self.sent += len(batch)
                return
            if status is not None and status != 429 and status < 500:
                # 400/401/413...: retrying cannot help. Drop and tell the user once.
                _warn_once(f"http{status}", f"llmops: server rejected events (HTTP {status})")
                break
            if attempt == self.max_retries or self._stop.is_set():
                break
            self._stop.wait(self.backoff * 2**attempt)
            if self._stop.is_set():
                break
        self.failed += len(batch)
        _warn_once("down", f"llmops: could not deliver events to {self.endpoint}; dropping")

    def _post(self, body: bytes, batch_id: str = "") -> int | None:
        if self._client is None:
            return None
        if self._deadline is not None and time.monotonic() > self._deadline:
            return None
        try:
            headers = {**self._headers, "X-LLMOps-Batch": batch_id} if batch_id else self._headers
            return self._client.post(self.endpoint, content=body, headers=headers).status_code
        except Exception:  # noqa: BLE001
            return None
