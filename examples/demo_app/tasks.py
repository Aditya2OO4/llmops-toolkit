"""Demo Celery app: a task that touches a database and makes an HTTP call.

Worker: celery -A examples.demo_app.tasks worker --loglevel=INFO --concurrency=2
Env: LLMOPS_DEMO_REDIS_URL (default redis://localhost:6379/0), LLMOPS_URL, LLMOPS_API_KEY.
"""

from __future__ import annotations

import logging
import os

import httpx
from celery import Celery
from sqlalchemy import create_engine, text

import llmops_toolkit as lo

log = logging.getLogger("demo.tasks")

if lo.get_settings().service == "unknown-service":  # not already initialised by the API process
    lo.init(service="demo", env="local")  # same service as the API: one app, one dashboard row
celery_app = Celery(
    "demo",
    broker=os.getenv("LLMOPS_DEMO_REDIS_URL", "redis://localhost:6379/0"),
    task_ignore_result=True,
)
lo.instrument_celery(celery_app)

_engine = create_engine("sqlite://")  # in-memory, per worker process


@celery_app.task(name="demo.process_item")
def process_item(item_id: int) -> int:
    log.info("processing item %s", item_id)
    with _engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS items (id INTEGER, note TEXT)"))
        conn.execute(text("INSERT INTO items VALUES (:id, 'seen')"), {"id": item_id})
        count = conn.execute(text("SELECT count(*) FROM items")).scalar_one()
    base = os.getenv("LLMOPS_URL", "http://localhost:8765")
    httpx.get(f"{base}/healthz", timeout=5)  # becomes an http_client span in the same trace
    return int(count)
