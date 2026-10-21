"""product UI: insights table (findings of the Needs attention engine, additive)

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
JSONT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "insights",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("fingerprint", sa.String(40), nullable=False),
        sa.Column("rule_id", sa.String(16), nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("critical", sa.Boolean, nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("first_seen", TS, nullable=False),
        sa.Column("last_seen", TS, nullable=False),
        sa.Column("resolved_at", TS),
        sa.Column("snoozed_until", TS),
        sa.Column("snoozed_rank", sa.Integer),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("why_it_matters", sa.String(500), nullable=False),
        sa.Column("what_to_check", JSONT, nullable=False),
        sa.Column("evidence", JSONT, nullable=False),
        sa.Column("how_decided", sa.String(1000), nullable=False),
    )
    op.create_index("ix_insights_service_env_status", "insights", ["service", "env", "status"])
    op.create_index("ix_insights_fingerprint", "insights", ["fingerprint"])


def downgrade() -> None:
    op.drop_table("insights")
