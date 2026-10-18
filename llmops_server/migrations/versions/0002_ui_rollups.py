"""product UI: minute/route/model rollups and a logs copy (additive)

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
JSONT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
ID = sa.Integer().with_variant(sa.BigInteger(), "postgresql")
HTTP_COLS = [f"h{i:02d}" for i in range(13)]  # 12 bounds + overflow
LLM_COLS = [f"l{i:02d}" for i in range(11)]  # 10 bounds + overflow


def _key(name: str, typ) -> sa.Column:
    return sa.Column(name, typ, primary_key=True, nullable=False)


def _ints(names: list[str]) -> list[sa.Column]:
    return [sa.Column(n, sa.Integer, nullable=False, server_default="0") for n in names]


def _cost() -> sa.Column:
    return sa.Column("cost_usd", sa.Float, nullable=False, server_default="0")


def _minute_key() -> list[sa.Column]:
    return [_key("service", sa.String(64)), _key("env", sa.String(32)), _key("bucket_ts", TS)]


def upgrade() -> None:
    op.create_table(
        "minute_rollups",
        *_minute_key(),
        *_ints(["events", "requests", "failed_5xx", "failed_4xx", *HTTP_COLS]),
        *_ints(["llm_calls", "llm_errors", "input_tokens", "output_tokens", *LLM_COLS]),
        *_ints(["tasks_ok", "tasks_failed"]),
        _cost(),
    )
    op.create_index("ix_minute_rollups_bucket", "minute_rollups", ["bucket_ts"])
    op.create_table(
        "route_rollups",
        *_minute_key(),
        _key("route", sa.String(200)),
        _key("method", sa.String(8)),
        *_ints(["requests", "failed_5xx", *HTTP_COLS]),
    )
    op.create_table(
        "model_rollups",
        *_minute_key(),
        _key("provider", sa.String(100)),
        _key("model", sa.String(100)),
        _key("prompt_version", sa.String(64)),
        *_ints(["calls", "errors", "input_tokens", "output_tokens", *LLM_COLS]),
        _cost(),
    )
    op.create_table(
        "logs",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("ts", TS, nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("level", sa.String(8), nullable=False),
        sa.Column("trace_id", sa.String(32)),
        sa.Column("span_id", sa.String(16)),
        sa.Column("logger", sa.String(200), nullable=False),
        sa.Column("msg", sa.String(8192), nullable=False),
        sa.Column("fields", JSONT, nullable=False),
    )
    op.create_index("ix_logs_service_env_ts", "logs", ["service", "env", "ts"])
    op.create_index("ix_logs_trace_id", "logs", ["trace_id"])


def downgrade() -> None:
    op.drop_table("logs")
    op.drop_table("model_rollups")
    op.drop_table("route_rollups")
    op.drop_table("minute_rollups")
