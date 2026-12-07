"""Check Verdicts: the Automated Check's decisions, kept for Moderators (docs/adr/0006).

A new table only; existing Reviews and Photos have no recorded verdicts (their
current ``moderation_reason`` still shows the latest one).

Revision ID: d7a2c5e9f1b3
Revises: c4e9a7d1b8f2
Create Date: 2026-12-07 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7a2c5e9f1b3"
down_revision: str | Sequence[str] | None = "c4e9a7d1b8f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

check_stage = postgresql.ENUM("FIRST_CHECK", "SECOND_OPINION", "AFTER_REPORTS", name="check_stage", create_type=False)
moderation_status = postgresql.ENUM(
    "PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW", name="moderation_status", create_type=False
)


def upgrade() -> None:
    """Add the check_verdicts table."""
    check_stage.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "check_verdicts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=True),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.Column("stage", check_stage, nullable=False),
        sa.Column("outcome", moderation_status, nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("(review_id IS NULL) <> (photo_id IS NULL)", name="ck_check_verdict_review_xor_photo"),
        sa.ForeignKeyConstraint(["photo_id"], ["photos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_check_verdicts_photo_id"), "check_verdicts", ["photo_id"], unique=False)
    op.create_index(op.f("ix_check_verdicts_review_id"), "check_verdicts", ["review_id"], unique=False)


def downgrade() -> None:
    """Drop the check_verdicts table."""
    op.drop_index(op.f("ix_check_verdicts_review_id"), table_name="check_verdicts")
    op.drop_index(op.f("ix_check_verdicts_photo_id"), table_name="check_verdicts")
    op.drop_table("check_verdicts")
    check_stage.drop(op.get_bind(), checkfirst=True)
