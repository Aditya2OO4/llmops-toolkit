"""Demo FastAPI app instrumented with llmops-toolkit (two lines: init + instrument_fastapi).

Run: LLMOPS_SERVICE=demo LLMOPS_API_KEY=... uvicorn examples.demo_app.app:app --port 8000
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI, HTTPException

import llmops_toolkit as lo

logging.basicConfig(level=logging.INFO)  # lets INFO records reach the SDK log handler
log = logging.getLogger("demo")

lo.init(service="demo", env="local")  # explicit args win; LLMOPS_URL / LLMOPS_API_KEY come from env
app = FastAPI(title="llmops demo app")
lo.instrument_fastapi(app)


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


@app.get("/error")
def error() -> dict[str, str]:
    log.error("about to fail")
    raise HTTPException(status_code=500, detail="demo failure")
