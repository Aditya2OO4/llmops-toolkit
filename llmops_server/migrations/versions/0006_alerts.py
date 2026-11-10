"""Guard G3: alert settings and the notification log (additive)

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
ID = sa.Integer().with_variant(sa.BigInteger(), "postgresql")
JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "alert_settings",
        sa.Column("service", sa.String(64), primary_key=True),
        sa.Column("env", sa.String(32), primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("enabled_since", TS),
        sa.Column("scope", sa.String(8), nullable=False),
        sa.Column("webhook_url", sa.String(500), nullable=False),
        sa.Column("webhook_secret", sa.String(200), nullable=False),
        sa.Column("emails", JSONType, nullable=False),
        sa.Column("quiet_enabled", sa.Boolean, nullable=False),
        sa.Column("quiet_start", sa.Integer, nullable=False),
        sa.Column("quiet_end", sa.Integer, nullable=False),
        sa.Column("quiet_allow_action", sa.Boolean, nullable=False),
        sa.Column("utc_offset_min", sa.Integer, nullable=False),
        sa.Column("digest_hour", sa.Integer, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "notifications",
        sa.Column("id", ID, primary_key=True, autoincrement=True),
        sa.Column("ts", TS, nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("env", sa.String(32), nullable=False),
        sa.Column("insight_id", sa.String(40)),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("error", sa.String(200), nullable=False),
    )
    op.create_index("ix_notifications_insight", "notifications", ["insight_id"])
    op.create_index("ix_notifications_app_ts", "notifications", ["service", "env", "ts"])


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("alert_settings")
