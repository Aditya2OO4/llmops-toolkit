"""Demo FastAPI app instrumented with llmops-toolkit (two lines: init + instrument_fastapi).

Run: LLMOPS_SERVICE=demo LLMOPS_API_KEY=... uvicorn examples.demo_app.app:app --port 8000
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Iterator

import httpx
from fastapi import FastAPI, HTTPException

import llmops_toolkit as lo

logging.basicConfig(level=logging.INFO)  # lets INFO records reach the SDK log handler
log = logging.getLogger("demo")

lo.init(service="demo")  # env, URL and API key come from LLMOPS_ENV / LLMOPS_URL / LLMOPS_API_KEY
app = FastAPI(title="llmops demo app")
lo.instrument_fastapi(app)


LLM_BASE = os.getenv("LLMOPS_DEMO_LLM_BASE_URL", "http://127.0.0.1:8089/v1")
LLM_KEY = os.getenv("LLMOPS_DEMO_LLM_API_KEY", "fake")


def _payload(prompt: str, stream: bool = False) -> dict:
    body: dict = {"model": "fake-model", "messages": [{"role": "user", "content": prompt}]}
    if stream:
        body.update(stream=True, stream_options={"include_usage": True})
    return body


@lo.track_llm(provider="fake", model="fake-model", prompt_version="v1")
def chat(prompt: str) -> dict:
    """One OpenAI-compatible request; groq/gemini/openai differ only by base URL + model."""
    return _chat(prompt, "fake-model")


def _chat(prompt: str, model: str) -> dict:
    resp = httpx.post(
        f"{LLM_BASE}/chat/completions",
        json={**_payload(prompt), "model": model},
        headers={"Authorization": f"Bearer {LLM_KEY}"},
        timeout=1.5,
    )
    resp.raise_for_status()
    return resp.json()


@lo.track_llm(provider="fake", model="fake-model", prompt_version="v1")
def chat_stream(prompt: str) -> Iterator[dict]:
    headers = {"Authorization": f"Bearer {LLM_KEY}"}
    url = f"{LLM_BASE}/chat/completions"
    with httpx.stream("POST", url, json=_payload(prompt, True), headers=headers, timeout=5) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("data: ") and line != "data: [DONE]":
                yield json.loads(line[6:])


@app.get("/llm")
def llm(
    prompt: str = "hello world", stream: bool = False, model: str = "", version: str = ""
) -> dict:
    """Prefix the prompt with [429], [timeout] or [badjson] to make the fake LLM misbehave.
    `model` / `version` pick another model and prompt version (AI usage demo, phase U5)."""
    log.info("calling the LLM (stream=%s)", stream)
    try:
        if model or version:
            m, v = model or "fake-model", version or "v1"
            tracked = lo.track_llm(provider="fake", model=m, prompt_version=v)(_chat)
            return {"reply": tracked(prompt, m)["choices"][0]["message"]["content"]}
        if stream:
            parts = []
            for chunk in chat_stream(prompt):
                choices = chunk.get("choices") or []
                parts.append((choices[0]["delta"].get("content") or "") if choices else "")
            return {"reply": "".join(parts).strip()}
        return {"reply": chat(prompt)["choices"][0]["message"]["content"]}
    except Exception as exc:  # the SDK already recorded the error; surface it as a 502
        raise HTTPException(status_code=502, detail=type(exc).__name__) from exc


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/items/{item_id}")
def get_item(item_id: int) -> dict[str, int]:
    log.info("fetching item %s", item_id)
    with lo.span("load_item", kind="db", attrs={"item_id": item_id}):
        pass
    return {"item_id": item_id}


@app.get("/enqueue/{item_id}")
def enqueue(item_id: int) -> dict[str, str]:
    from examples.demo_app.tasks import process_item  # imported lazily: needs Redis settings

    log.info("enqueueing item %s", item_id)
    result = process_item.delay(item_id)
    return {"task_id": result.id}


@app.get("/slow")
async def slow() -> dict[str, bool]:
    log.info("slow endpoint called")
    await asyncio.sleep(0.3)
    return {"slow": True}


@app.get("/checkout")
def checkout(order: int = 0, fail: bool = False) -> dict[str, int]:
    """One route that can fail and recover (U3 stack check: a problem appears, then resolves)."""
    if fail:
        log.error("payment provider rejected order %s", order)
        raise HTTPException(status_code=500, detail="payment failed")
    return {"order": order}


@app.get("/error")
def error() -> dict[str, str]:
    log.error("about to fail")
    raise HTTPException(status_code=500, detail="demo failure")
