"""POST /v1/ingest (docs/EVENT_CONTRACT.md)."""

from __future__ import annotations

import json
import time
import zlib

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from llmops_server import batch_ids, beacon, metrics
from llmops_server.auth import check_api_key
from llmops_server.routing import route
from llmops_server.schemas import Event, EventRejected, InteractionEvent, parse_event

MAX_BODY = 1_048_576  # 1 MB, applied to the raw body and to the decompressed body
MAX_EVENTS = 500
MAX_ERRORS_REPORTED = 100

router = APIRouter()


async def _read_body(request: Request, limit: int = MAX_BODY) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        raise HTTPException(413, "body too large")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, "body too large")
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


def _limits(state) -> tuple[beacon.Limiter, beacon.Budget]:
    if not hasattr(state, "beacon_limiter"):
        cfg = state.settings
        state.beacon_limiter = beacon.Limiter(cfg.beacon_max_per_prefix)
        state.beacon_budget = beacon.Budget(cfg.beacon_max_per_minute, cfg.beacon_max_per_day)
    return state.beacon_limiter, state.beacon_budget


def _batches(state) -> batch_ids.RecentBatches:
    if not hasattr(state, "recent_batches"):
        state.recent_batches = batch_ids.RecentBatches()
    return state.recent_batches


@router.post("/v1/ingest", status_code=202)
async def ingest(request: Request) -> JSONResponse:
    state = request.app.state
    settings = state.settings
    is_beacon = False
    if not check_api_key(request.headers.get("authorization"), settings.api_key):
        # guard.js (browser): the public beacon key, interaction events only
        if not beacon.key_ok(request.query_params.get("key"), beacon.public_key(settings)):
            raise HTTPException(401, "missing or wrong API key")
        if not beacon.origin_ok(request.headers.get("origin"), settings.beacon_allowed_origins):
            raise HTTPException(403, "this page is not allowed to send reports")
        is_beacon = True
    body = await _read_body(request, beacon.MAX_BEACON_BODY if is_beacon else MAX_BODY)
    raw_events = _parse_json_array(_decode(body, request.headers.get("content-encoding")))
    if is_beacon and len(raw_events) > beacon.MAX_BEACON_EVENTS:
        raise HTTPException(413, f"more than {beacon.MAX_BEACON_EVENTS} events")
    # Only the database queue decides 429. A full Loki queue drops log lines for Loki alone: they
    # are also in PostgreSQL, and spans and LLM events must not wait for a slow log store (F-018).
    if state.writer.overloaded:
        raise HTTPException(429, "server overloaded", headers={"Retry-After": "1"})

    # A resend of a batch we already stored (the client timed out first): same answer, no rows.
    batch_id = None if is_beacon else batch_ids.clean(request.headers.get(batch_ids.HEADER))
    if batch_id and (answer := _batches(state).get("sdk", batch_id)) is not None:
        metrics.batches_deduplicated_total.inc()
        return JSONResponse(status_code=202, content=answer)

    now = time.time()
    client = beacon.visitor(request, settings.guard_salt) if is_beacon else ""
    if is_beacon:
        limiter, budget = _limits(state)
        n = len(raw_events)
        if not budget.allow_minute(n, now) or not limiter.allow(
            beacon.prefix_key(request, settings.guard_salt), n, now
        ):
            raise HTTPException(429, "too many reports", headers={"Retry-After": "10"})
    accepted: list[Event] = []
    errors: list[dict] = []
    for index, raw in enumerate(raw_events):
        try:
            event = parse_event(raw)
            if is_beacon and not isinstance(event, InteractionEvent):
                raise EventRejected("not_allowed", "this key may only send interaction events")
            if is_beacon and isinstance(event, InteractionEvent):
                if event.service not in state.known_apps:
                    raise EventRejected("unknown_app", "this app has not sent events with its key")
                if not beacon.page_ok(event.page):
                    raise EventRejected("invalid_schema", "page must be a path such as /cart/:id")
                if not budget.take_row(event.service, now):
                    raise EventRejected(
                        "over_budget", "daily report budget for this app is used up"
                    )
                event.client = client  # never trust a client-supplied id
                event.ts = beacon.clamp_ts(event.ts, now)
            accepted.append(event)
        except EventRejected as exc:
            metrics.events_rejected_total.labels(exc.reason).inc()
            if len(errors) < MAX_ERRORS_REPORTED:
                errors.append({"index": index, "reason": exc.detail})
    route(accepted, state.writer, state.loki)
    if not is_beacon:  # beacon reports never create apps or `llmops doctor` entries
        state.known_apps.add({e.service for e in accepted})
        state.services.record(accepted)
    answer = {
        "accepted": len(accepted),
        "rejected": len(raw_events) - len(accepted),
        "errors": errors,
    }
    if batch_id:  # no await since the check above, so a concurrent resend cannot slip between
        _batches(state).remember("sdk", batch_id, answer)
    return JSONResponse(status_code=202, content=answer)
