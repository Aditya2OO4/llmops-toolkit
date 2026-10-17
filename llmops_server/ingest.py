"""POST /v1/ingest (docs/EVENT_CONTRACT.md)."""

from __future__ import annotations

import json
import zlib

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from llmops_server import metrics
from llmops_server.auth import check_api_key
from llmops_server.routing import route
from llmops_server.schemas import Event, EventRejected, parse_event

MAX_BODY = 1_048_576  # 1 MB, applied to the raw body and to the decompressed body
MAX_EVENTS = 500
MAX_ERRORS_REPORTED = 100

router = APIRouter()


async def _read_body(request: Request) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY:
        raise HTTPException(413, "body over 1 MB")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_BODY:
            raise HTTPException(413, "body over 1 MB")
    return bytes(buf)


def _decode(body: bytes, encoding: str | None) -> bytes:
    enc = (encoding or "identity").lower()
    if enc == "identity":
        return body
    if enc != "gzip":
        raise HTTPException(400, f"unsupported Content-Encoding: {enc}")
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = d.decompress(body, MAX_BODY + 1)
    except zlib.error as exc:
        raise HTTPException(400, "invalid gzip body") from exc
    if len(out) > MAX_BODY:
        raise HTTPException(413, "body over 1 MB after decompression")
    return out


def _parse_json_array(data: bytes) -> list:
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "body is not valid JSON") from exc
    if not isinstance(payload, list):
        raise HTTPException(400, "body must be a JSON array of events")
    if len(payload) > MAX_EVENTS:
        raise HTTPException(413, f"more than {MAX_EVENTS} events")
    return payload


@router.post("/v1/ingest", status_code=202)
async def ingest(request: Request) -> JSONResponse:
    state = request.app.state
    if not check_api_key(request.headers.get("authorization"), state.settings.api_key):
        raise HTTPException(401, "missing or wrong API key")
    body = await _read_body(request)
    raw_events = _parse_json_array(_decode(body, request.headers.get("content-encoding")))
    if state.writer.overloaded or state.loki.overloaded:
        raise HTTPException(429, "server overloaded", headers={"Retry-After": "1"})

    accepted: list[Event] = []
    errors: list[dict] = []
    for index, raw in enumerate(raw_events):
        try:
            accepted.append(parse_event(raw))
        except EventRejected as exc:
            metrics.events_rejected_total.labels(exc.reason).inc()
            if len(errors) < MAX_ERRORS_REPORTED:
                errors.append({"index": index, "reason": exc.detail})
    route(accepted, state.writer, state.loki)
    state.services.record(accepted)
    return JSONResponse(
        status_code=202,
        content={
            "accepted": len(accepted),
            "rejected": len(raw_events) - len(accepted),
            "errors": errors,
        },
    )
