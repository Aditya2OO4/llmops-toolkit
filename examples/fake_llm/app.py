"""Fake OpenAI-compatible LLM server for CI and demos (no real API keys, deterministic).

POST /v1/chat/completions
  prompt_tokens     = number of whitespace-separated words across all messages
  completion_tokens = 5 (the reply is "this is a fake reply")
Markers anywhere in the message text select a behaviour:
  [429]      -> HTTP 429 rate-limit error (with Retry-After)
  [timeout]  -> sleep 5 s before answering (clients with a short timeout fail)
  [badjson]  -> HTTP 200 with a body that is not JSON
`"stream": true` returns server-sent events: a role chunk after ~0.2 s (time to first token),
one chunk per word, a finish chunk, and (with stream_options.include_usage) a usage chunk.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

REPLY = "this is a fake reply"
FIRST_TOKEN_DELAY_S = 0.2
TOKEN_DELAY_S = 0.05
TIMEOUT_SLEEP_S = 5.0

app = FastAPI(title="fake-llm")


def _chunk(model: str, delta: dict[str, Any], finish: str | None = None) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def _sse(obj: dict[str, Any] | str) -> str:
    return f"data: {obj if isinstance(obj, str) else json.dumps(obj)}\n\n"


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat(request: Request) -> Response:
    body = await request.json()
    model = body.get("model", "fake-model")
    text = " ".join(str(m.get("content", "")) for m in body.get("messages", []))
    prompt_tokens = len(text.split())
    completion_tokens = len(REPLY.split())
    usage = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }

    if "[429]" in text:
        return JSONResponse(
            {"error": {"message": "Rate limit reached", "type": "rate_limit_error"}},
            status_code=429,
            headers={"Retry-After": "1"},
        )
    if "[timeout]" in text:
        await asyncio.sleep(TIMEOUT_SLEEP_S)
    if "[badjson]" in text:
        return Response("<html>not json</html>", media_type="application/json")

    if not body.get("stream"):
        return JSONResponse(
            {
                "id": "chatcmpl-fake",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": REPLY},
                        "finish_reason": "stop",
                    }
                ],
                "usage": usage,
            }
        )

    include_usage = bool((body.get("stream_options") or {}).get("include_usage"))

    async def events() -> AsyncIterator[str]:
        await asyncio.sleep(FIRST_TOKEN_DELAY_S)
        yield _sse(_chunk(model, {"role": "assistant", "content": ""}))
        for word in REPLY.split():
            yield _sse(_chunk(model, {"content": word + " "}))
            await asyncio.sleep(TOKEN_DELAY_S)
        yield _sse(_chunk(model, {}, "stop"))
        if include_usage:
            final = _chunk(model, {})
            final["choices"] = []
            final["usage"] = usage
            yield _sse(final)
        yield _sse("[DONE]")

    return StreamingResponse(events(), media_type="text/event-stream")
