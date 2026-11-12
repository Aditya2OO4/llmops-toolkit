"""review-1 F-011: one llm_calls row per (trace_id, span_id), so a resent batch is not counted twice

Revision ID: 0007
Revises: 0006

Existing duplicates (older rows from resent batches) are removed first, keeping the oldest. Rollups
already counted them; `llmops backfill` rebuilds the last days if the numbers matter.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM llm_calls WHERE id NOT IN "
        "(SELECT MIN(id) FROM llm_calls GROUP BY trace_id, span_id)"
    )
    op.create_index("uq_llm_calls_span", "llm_calls", ["trace_id", "span_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_llm_calls_span", table_name="llm_calls")
