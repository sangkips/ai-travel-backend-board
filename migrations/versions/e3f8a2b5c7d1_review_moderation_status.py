"""review moderation status

Adds Moderation Status to reviews (docs/adr/0002). Reviews written before
moderation existed are already public, so they become APPROVED; new rows
default to PENDING.

Revision ID: e3f8a2b5c7d1
Revises: d7b2c9e4a1f6
Create Date: 2026-11-30 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e3f8a2b5c7d1"
down_revision: str | Sequence[str] | None = "d7b2c9e4a1f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

moderation_status = postgresql.ENUM("PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW", name="moderation_status")


def upgrade() -> None:
    """Upgrade schema."""
    moderation_status.create(op.get_bind(), checkfirst=True)
    # Existing reviews are already public: backfill them as APPROVED, then default new rows to PENDING.
    op.add_column(
        "reviews", sa.Column("moderation_status", moderation_status, server_default="APPROVED", nullable=False)
    )
    op.alter_column("reviews", "moderation_status", server_default="PENDING")
    op.create_index(op.f("ix_reviews_moderation_status"), "reviews", ["moderation_status"], unique=False)

    op.add_column("reviews", sa.Column("moderation_reason", sa.Text(), nullable=True))
    op.add_column("reviews", sa.Column("check_attempts", sa.Integer(), server_default="0", nullable=False))
    op.add_column("reviews", sa.Column("next_check_at", sa.DateTime(), nullable=True))
    op.create_index(op.f("ix_reviews_next_check_at"), "reviews", ["next_check_at"], unique=False)
    op.add_column("reviews", sa.Column("checking_until", sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("reviews", "checking_until")
    op.drop_index(op.f("ix_reviews_next_check_at"), table_name="reviews")
    op.drop_column("reviews", "next_check_at")
    op.drop_column("reviews", "check_attempts")
    op.drop_column("reviews", "moderation_reason")
    op.drop_index(op.f("ix_reviews_moderation_status"), table_name="reviews")
    op.drop_column("reviews", "moderation_status")
    moderation_status.drop(op.get_bind(), checkfirst=True)
