"""Product UI tables (docs/UI_ARCHITECTURE.md Section 2): per-minute rollups, a logs copy, insights.

Rollups are written at ingest (same transaction as the raw rows) and rebuilt by the backfill.
`service` is the repo's name for what the UI calls an "app". Histogram bucket counts are one
integer column per bucket (h00.. for HTTP, l00.. for LLM latency) so the same schema works on
PostgreSQL and the SQLite dev fallback; bounds are the ones in llmops_server/metrics.py.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, Table

from llmops_server.models import Base, IdType, JSONType

TS = DateTime(timezone=True)

# Upper bounds in ms; the last column of each set counts everything above the last bound.
HTTP_BOUNDS_MS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000)
LLM_BOUNDS_MS = (100, 250, 500, 1000, 2000, 4000, 8000, 16000, 32000, 60000)
HTTP_COLS = tuple(f"h{i:02d}" for i in range(len(HTTP_BOUNDS_MS) + 1))
LLM_COLS = tuple(f"l{i:02d}" for i in range(len(LLM_BOUNDS_MS) + 1))

KEY_MINUTE = ("service", "env", "bucket_ts")
KEY_ROUTE = (*KEY_MINUTE, "route", "method")
KEY_MODEL = (*KEY_MINUTE, "provider", "model", "prompt_version")

MINUTE_INT = (
    "events",
    "requests",
    "failed_5xx",
    "failed_4xx",
    *HTTP_COLS,
    "llm_calls",
    "llm_errors",
    "input_tokens",
    "output_tokens",
    *LLM_COLS,
    "tasks_ok",
    "tasks_failed",
)
ROUTE_INT = ("requests", "failed_5xx", *HTTP_COLS)
MODEL_INT = ("calls", "errors", "input_tokens", "output_tokens", *LLM_COLS)


def _key_cols(names: tuple[str, ...]) -> list[Column]:
    sizes = {"service": 64, "env": 32, "route": 200, "method": 8}
    sizes |= {"provider": 100, "model": 100, "prompt_version": 64}
    return [
        Column(n, TS if n == "bucket_ts" else String(sizes[n]), primary_key=True, nullable=False)
        for n in names
    ]


def _counters(names: tuple[str, ...], cost: bool) -> list[Column]:
    cols = [Column(n, Integer, nullable=False, default=0) for n in names]
    if cost:
        cols.append(Column("cost_usd", Float, nullable=False, default=0.0))
    return cols


minute_rollups = Table(
    "minute_rollups", Base.metadata, *_key_cols(KEY_MINUTE), *_counters(MINUTE_INT, cost=True)
)
route_rollups = Table(
    "route_rollups", Base.metadata, *_key_cols(KEY_ROUTE), *_counters(ROUTE_INT, cost=False)
)
model_rollups = Table(
    "model_rollups", Base.metadata, *_key_cols(KEY_MODEL), *_counters(MODEL_INT, cost=True)
)
Index("ix_minute_rollups_bucket", minute_rollups.c.bucket_ts)

logs = Table(
    "logs",
    Base.metadata,
    Column("id", IdType, primary_key=True, autoincrement=True),
    Column("ts", TS, nullable=False),
    Column("service", String(64), nullable=False),
    Column("env", String(32), nullable=False),
    Column("level", String(8), nullable=False),
    Column("trace_id", String(32)),
    Column("span_id", String(16)),
    Column("logger", String(200), nullable=False),
    Column("msg", String(8192), nullable=False),
    Column("fields", JSONType, nullable=False),
)
Index("ix_logs_service_env_ts", logs.c.service, logs.c.env, logs.c.ts)
Index("ix_logs_trace_id", logs.c.trace_id)

# docs/INSIGHTS.md: one row per occurrence of a problem. `fingerprint` (rule + app + env + subject)
# identifies the problem; at most one open row per fingerprint, a recurrence after resolving is new.
insights = Table(
    "insights",
    Base.metadata,
    Column("id", String(40), primary_key=True),
    Column("fingerprint", String(40), nullable=False),
    Column("rule_id", String(16), nullable=False),
    Column("service", String(64), nullable=False),
    Column("env", String(32), nullable=False),
    Column("subject", String(300), nullable=False),
    Column("severity", String(8), nullable=False),
    Column("critical", Boolean, nullable=False),
    Column("status", String(8), nullable=False),
    Column("first_seen", TS, nullable=False),
    Column("last_seen", TS, nullable=False),
    Column("resolved_at", TS),
    Column("snoozed_until", TS),
    Column("snoozed_rank", Integer),  # severity rank when snoozed; higher later = re-appears
    Column("title", String(500), nullable=False),
    Column("why_it_matters", String(500), nullable=False),
    Column("what_to_check", JSONType, nullable=False),
    Column("evidence", JSONType, nullable=False),
    Column("how_decided", String(1000), nullable=False),
)
Index("ix_insights_service_env_status", insights.c.service, insights.c.env, insights.c.status)
Index("ix_insights_fingerprint", insights.c.fingerprint)

# Guard (docs/GUARD.md): requests per anonymous client, route and status class, per minute.
KEY_CLIENT = (*KEY_MINUTE, "client", "route", "status_class", "ua_family")
CLIENT_INT = ("requests",)
client_rollups = Table(
    "client_rollups",
    Base.metadata,
    *[
        Column(n, TS if n == "bucket_ts" else String(sz), primary_key=True, nullable=False)
        for n, sz in zip(KEY_CLIENT, (64, 32, 0, 24, 200, 3, 24), strict=True)
    ],
    Column("requests", Integer, nullable=False, default=0),
)
Index("ix_client_rollups_client", client_rollups.c.service, client_rollups.c.client)

# Guard browser beacon (docs/GUARD.md 1b): one row per timing report. Numbers only, no content.
interactions = Table(
    "interactions",
    Base.metadata,
    Column("id", IdType, primary_key=True, autoincrement=True),
    Column("ts", TS, nullable=False),
    Column("service", String(64), nullable=False),
    Column("env", String(32), nullable=False),
    Column("client", String(24), nullable=False),
    Column("page", String(200), nullable=False),
    Column("input_mode", String(16), nullable=False),
    Column("ms_to_first_action", Float),
    Column("click_gap_ms_p10", Float),
    Column("click_gap_ms_median", Float),
    Column("clicks", Integer, nullable=False),
    Column("keys", Integer, nullable=False),
    Column("pages_per_min", Integer, nullable=False),
    Column("nav_gap_ms_min", Float),
    Column("form_fill_ms", Float),
    Column("form_fields", Integer, nullable=False),
    Column("autofill", Boolean, nullable=False),
    Column("pointer_moved_before_click", Boolean, nullable=False),
    Column("scrolled_before_click", Boolean, nullable=False),
    Column("untrusted_events", Integer, nullable=False),
)
Index("ix_interactions_app_ts", interactions.c.service, interactions.c.env, interactions.c.ts)

# Visitors the owner chose to ignore (route "" = the whole client; else "expected on that route").
guard_ignores = Table(
    "guard_ignores",
    Base.metadata,
    Column("service", String(64), primary_key=True),
    Column("env", String(32), primary_key=True),
    Column("client", String(24), primary_key=True),
    Column("route", String(200), primary_key=True),
    Column("created_at", TS, nullable=False),
)

# Guard notifications (docs/GUARD.md Section 7, G3): per app/env settings and a send log.
# Everything is off until the owner turns it on; `enabled_since` stops old findings from being sent.
alert_settings = Table(
    "alert_settings",
    Base.metadata,
    Column("service", String(64), primary_key=True),
    Column("env", String(32), primary_key=True),
    Column("enabled", Boolean, nullable=False),
    Column("enabled_since", TS),
    Column("scope", String(8), nullable=False),  # guard | all
    Column("webhook_url", String(500), nullable=False),
    Column("webhook_secret", String(200), nullable=False),
    Column("emails", JSONType, nullable=False),
    Column("quiet_enabled", Boolean, nullable=False),
    Column("quiet_start", Integer, nullable=False),  # hour 0-23, in the owner's own time
    Column("quiet_end", Integer, nullable=False),
    Column("quiet_allow_action", Boolean, nullable=False),
    Column("utc_offset_min", Integer, nullable=False),
    Column("digest_hour", Integer, nullable=False),
    Column("updated_at", TS, nullable=False),
)

notifications = Table(
    "notifications",
    Base.metadata,
    Column("id", IdType, primary_key=True, autoincrement=True),
    Column("ts", TS, nullable=False),
    Column("service", String(64), nullable=False),
    Column("env", String(32), nullable=False),
    Column("insight_id", String(40)),  # empty for a test message
    Column("channel", String(8), nullable=False),  # webhook | email
    Column("kind", String(10), nullable=False),  # immediate | digest | test
    Column("status", String(8), nullable=False),  # sent | failed
    Column("error", String(200), nullable=False),
)
Index("ix_notifications_insight", notifications.c.insight_id)
Index("ix_notifications_app_ts", notifications.c.service, notifications.c.env, notifications.c.ts)

ROLLUPS = {
    "minute_rollups": (minute_rollups, KEY_MINUTE),
    "route_rollups": (route_rollups, KEY_ROUTE),
    "model_rollups": (model_rollups, KEY_MODEL),
    "client_rollups": (client_rollups, KEY_CLIENT),
}
