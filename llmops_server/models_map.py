"""App map tables (docs/APP_MAP.md section 3.1): steps, 10-minute step rollups, and arrows.

Written at ingest in the same transaction as the raw rows (llmops_server/appmap/) and rebuilt by the
backfill. Histogram columns reuse the HTTP bounds of models_ui, so "typical" is computed the same
way everywhere. `service` is the repo's name for what the UI calls an "app".
"""

from __future__ import annotations

from sqlalchemy import Column, Float, Index, Integer, String, Table

from llmops_server.models import Base
from llmops_server.models_ui import HTTP_COLS, TS

BUCKET_S = 600  # step rollups and arrows are kept in 10-minute buckets
STEP_ID = String(15)  # "st_" + 12 hex

steps = Table(
    "steps",
    Base.metadata,
    Column("service", String(64), primary_key=True),
    Column("env", String(32), primary_key=True),
    Column("step_id", STEP_ID, primary_key=True),
    Column("kind", String(16), nullable=False),
    Column("key", String(300), nullable=False),
    Column("title", String(300), nullable=False),
    Column("detail", String(100)),
    Column("label", String(80)),
    Column("function", String(200)),
    Column("file", String(200)),
    Column("line", Integer),
    Column("code_seen_at", TS),
    Column("first_seen", TS, nullable=False),
    Column("last_seen", TS, nullable=False),
    Column("last_error_ts", TS),
    Column("last_error_trace_id", String(32)),
    Column("last_error_type", String(100)),
)

STEP_INT = ("calls", "errors", *HTTP_COLS, "input_tokens", "output_tokens")
EDGE_INT = ("calls", "errors")

step_rollups = Table(
    "step_rollups",
    Base.metadata,
    Column("service", String(64), primary_key=True),
    Column("env", String(32), primary_key=True),
    Column("bucket_ts", TS, primary_key=True),
    Column("step_id", STEP_ID, primary_key=True),
    *[Column(n, Integer, nullable=False, default=0) for n in STEP_INT],
    Column("duration_ms_sum", Float, nullable=False, default=0.0),
    Column("cost_usd", Float, nullable=False, default=0.0),
)
Index(
    "ix_step_rollups_bucket", step_rollups.c.service, step_rollups.c.env, step_rollups.c.bucket_ts
)

step_edges = Table(
    "step_edges",
    Base.metadata,
    Column("service", String(64), primary_key=True),
    Column("env", String(32), primary_key=True),
    Column("bucket_ts", TS, primary_key=True),
    Column("parent_step", STEP_ID, primary_key=True),
    Column("child_step", STEP_ID, primary_key=True),
    *[Column(n, Integer, nullable=False, default=0) for n in EDGE_INT],
    Column("duration_ms_sum", Float, nullable=False, default=0.0),
)

# name -> (table, key columns): used by retention
MAP_TABLES = {
    "step_rollups": (step_rollups, ("service", "env", "bucket_ts", "step_id")),
    "step_edges": (step_edges, ("service", "env", "bucket_ts", "parent_step", "child_step")),
}
