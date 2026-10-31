"""Guard: per-client request counts and the ignore list (additive)

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "client_rollups",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("bucket_ts", TS, primary_key=True),
        sa.Column("client", sa.String(24), primary_key=True),
        sa.Column("route", sa.String(200), primary_key=True),
        sa.Column("status_class", sa.String(3), primary_key=True),
        sa.Column("ua_family", sa.String(24), primary_key=True),
        sa.Column("requests", sa.Integer, nullable=False),
    )
    op.create_index("ix_client_rollups_client", "client_rollups", ["service", "client"])
    op.create_table(
        "guard_ignores",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("client", sa.String(24), primary_key=True),
        sa.Column("route", sa.String(200), primary_key=True),
        sa.Column("created_at", TS, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("guard_ignores")
    op.drop_table("client_rollups")
