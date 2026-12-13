"""Track deadline extraction on each document.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A constant server default: Postgres 11+ adds the column without rewriting the table.
    op.add_column(
        "documents",
        sa.Column(
            "extraction_status", sa.String(16), server_default=sa.text("'pending'"), nullable=False
        ),
    )
    op.add_column(
        "documents", sa.Column("extraction_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("documents", sa.Column("extraction_error", sa.String(255), nullable=True))
    op.create_check_constraint(
        op.f("ck_documents_extraction_status_valid"),  # final name, matching the model's convention
        "documents",
        "extraction_status IN ('pending', 'queued', 'running', 'done', 'failed')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_documents_extraction_status_valid"), "documents", type_="check")
    op.drop_column("documents", "extraction_error")
    op.drop_column("documents", "extraction_started_at")
    op.drop_column("documents", "extraction_status")
