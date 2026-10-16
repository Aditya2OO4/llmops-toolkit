"""initial schema: spans, llm_calls, tasks, eval_runs, eval_scores

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
JSONT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
ID = sa.Integer().with_variant(sa.BigInteger(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "spans",
        sa.Column("trace_id", sa.String(32), primary_key=True),
        sa.Column("span_id", sa.String(16), primary_key=True),
        sa.Column("parent_id", sa.String(16)),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("start_ts", TS, nullable=False),
        sa.Column("duration_ms", sa.Float, nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("attrs", JSONT, nullable=False),
    )
    op.create_index("ix_spans_service_start_ts", "spans", ["service", "start_ts"])

    op.create_table(
        "llm_calls",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("trace_id", sa.String(32), nullable=False),
        sa.Column("span_id", sa.String(16), nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("prompt_version", sa.String(64)),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column("cost_usd", sa.Float, nullable=False),
        sa.Column("latency_ms", sa.Float, nullable=False),
        sa.Column("ttft_ms", sa.Float),
        sa.Column("streaming", sa.Boolean, nullable=False),
        sa.Column("error", sa.String(16)),
        sa.Column("ts", TS, nullable=False),
    )
    op.create_index("ix_llm_calls_service_ts", "llm_calls", ["service", "ts"])
    op.create_index("ix_llm_calls_trace_id", "llm_calls", ["trace_id"])

    op.create_table(
        "tasks",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("task", sa.String(200), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("duration_ms", sa.Float),
        sa.Column("retries", sa.Integer, nullable=False),
        sa.Column("queue", sa.String(200)),
        sa.Column("trace_id", sa.String(32)),
        sa.Column("ts", TS, nullable=False),
    )
    op.create_index("ix_tasks_service_ts", "tasks", ["service", "ts"])
    op.create_index("ix_tasks_trace_id", "tasks", ["trace_id"])

    op.create_table(
        "eval_runs",
        sa.Column("run_id", sa.String(64), primary_key=True),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("git_sha", sa.String(40)),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("started_at", TS, nullable=False),
    )
    op.create_index("ix_eval_runs_service_started", "eval_runs", ["service", "started_at"])

    op.create_table(
        "eval_scores",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(128), nullable=False),
        sa.Column("evaluator", sa.String(64), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("raw", sa.Float),
        sa.Column("passed", sa.Boolean, nullable=False),
        sa.Column("reason", sa.String(1024)),
        sa.Column("trace_id", sa.String(32)),
        sa.Column("ts", TS, nullable=False),
        sa.UniqueConstraint("run_id", "case_id", "evaluator", name="uq_eval_scores_case"),
    )
    op.create_index("ix_eval_scores_trace_id", "eval_scores", ["trace_id"])


def downgrade() -> None:
    for table in ("eval_scores", "eval_runs", "tasks", "llm_calls", "spans"):
        op.drop_table(table)
