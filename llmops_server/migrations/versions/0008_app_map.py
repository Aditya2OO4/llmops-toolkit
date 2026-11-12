"""App map: steps, 10-minute step rollups and arrows (additive; docs/APP_MAP.md section 3.1)

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
STEP_ID = sa.String(15)
HIST = [f"h{i:02d}" for i in range(13)]


def counters(names):
    return [sa.Column(n, sa.Integer, nullable=False) for n in names]


def upgrade() -> None:
    op.create_table(
        "steps",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("step_id", STEP_ID, primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("key", sa.String(300), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.String(100)),
        sa.Column("label", sa.String(80)),
        sa.Column("function", sa.String(200)),
        sa.Column("file", sa.String(200)),
        sa.Column("line", sa.Integer),
        sa.Column("code_seen_at", TS),
        sa.Column("first_seen", TS, nullable=False),
        sa.Column("last_seen", TS, nullable=False),
        sa.Column("last_error_ts", TS),
        sa.Column("last_error_trace_id", sa.String(32)),
        sa.Column("last_error_type", sa.String(100)),
    )
    op.create_table(
        "step_rollups",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("bucket_ts", TS, primary_key=True),
        sa.Column("step_id", STEP_ID, primary_key=True),
        *counters(["calls", "errors", *HIST, "input_tokens", "output_tokens"]),
        sa.Column("duration_ms_sum", sa.Float, nullable=False),
        sa.Column("cost_usd", sa.Float, nullable=False),
    )
    op.create_index("ix_step_rollups_bucket", "step_rollups", ["service", "env", "bucket_ts"])
    op.create_table(
        "step_edges",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("bucket_ts", TS, primary_key=True),
        sa.Column("parent_step", STEP_ID, primary_key=True),
        sa.Column("child_step", STEP_ID, primary_key=True),
        *counters(["calls", "errors"]),
        sa.Column("duration_ms_sum", sa.Float, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("step_edges")
    op.drop_index("ix_step_rollups_bucket", table_name="step_rollups")
    op.drop_table("step_rollups")
    op.drop_table("steps")
