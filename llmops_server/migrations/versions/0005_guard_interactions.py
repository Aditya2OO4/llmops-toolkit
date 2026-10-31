"""Guard G1: interactions table (browser timing beacon, additive)

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
ID = sa.Integer().with_variant(sa.BigInteger(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "interactions",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("ts", TS, nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("client", sa.String(24), nullable=False),
        sa.Column("page", sa.String(200), nullable=False),
        sa.Column("input_mode", sa.String(16), nullable=False),
        sa.Column("ms_to_first_action", sa.Float),
        sa.Column("click_gap_ms_p10", sa.Float),
        sa.Column("click_gap_ms_median", sa.Float),
        sa.Column("clicks", sa.Integer, nullable=False),
        sa.Column("keys", sa.Integer, nullable=False),
        sa.Column("pages_per_min", sa.Integer, nullable=False),
        sa.Column("nav_gap_ms_min", sa.Float),
        sa.Column("form_fill_ms", sa.Float),
        sa.Column("form_fields", sa.Integer, nullable=False),
        sa.Column("autofill", sa.Boolean, nullable=False),
        sa.Column("pointer_moved_before_click", sa.Boolean, nullable=False),
        sa.Column("scrolled_before_click", sa.Boolean, nullable=False),
        sa.Column("untrusted_events", sa.Integer, nullable=False),
    )
    op.create_index("ix_interactions_app_ts", "interactions", ["service", "env", "ts"])


def downgrade() -> None:
    op.drop_table("interactions")
