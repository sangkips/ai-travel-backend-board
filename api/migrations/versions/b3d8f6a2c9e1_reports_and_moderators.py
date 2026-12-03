"""reports and moderators

Slice 6a: Reports of Reviews and Photos (GLOSSARY.md: Report), the Moderator
permission, and notifications telling authors why their content was Rejected.

Backfills: Reviews already Approved count as first approved when written, and
Approved Photos as published when uploaded, so restoring them later neither
re-notifies Discoverers nor looks for originals that were deleted long ago.

Revision ID: b3d8f6a2c9e1
Revises: a7c4e1f9b2d6
Create Date: 2026-12-03 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3d8f6a2c9e1"
down_revision: str | Sequence[str] | None = "a7c4e1f9b2d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

report_reason = postgresql.ENUM(
    "SPAM", "ABUSIVE", "EXPLICIT", "PERSONAL_INFO", "OTHER", name="report_reason", create_type=False
)
notification_kind = postgresql.ENUM(
    "REVIEW_ON_YOUR_PLACE", "REVIEW_REJECTED", "PHOTO_REJECTED", name="notification_kind", create_type=False
)


def upgrade() -> None:
    """Add Reports, the Moderator flag, and moderation notifications."""
    bind = op.get_bind()
    report_reason.create(bind, checkfirst=True)
    notification_kind.create(bind, checkfirst=True)

    op.create_table(
        "reports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("reporter_id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=True),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.Column("reason", report_reason, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("(review_id IS NULL) <> (photo_id IS NULL)", name="ck_report_review_xor_photo"),
        sa.ForeignKeyConstraint(["photo_id"], ["photos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reporter_id", "photo_id", name="uq_report_reporter_photo"),
        sa.UniqueConstraint("reporter_id", "review_id", name="uq_report_reporter_review"),
    )
    op.create_index(op.f("ix_reports_photo_id"), "reports", ["photo_id"], unique=False)
    op.create_index(op.f("ix_reports_reporter_id"), "reports", ["reporter_id"], unique=False)
    op.create_index(op.f("ix_reports_review_id"), "reports", ["review_id"], unique=False)

    op.add_column("notifications", sa.Column("photo_id", sa.UUID(), nullable=True))
    op.add_column(
        "notifications",
        sa.Column("kind", notification_kind, server_default="REVIEW_ON_YOUR_PLACE", nullable=False),
    )
    op.add_column("notifications", sa.Column("reason", sa.Text(), nullable=True))
    op.create_foreign_key(
        "notifications_photo_id_fkey", "notifications", "photos", ["photo_id"], ["id"], ondelete="SET NULL"
    )

    op.add_column("photos", sa.Column("published_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE photos SET published_at = created_at WHERE moderation_status = 'APPROVED'")
    op.add_column("reviews", sa.Column("first_approved_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE reviews SET first_approved_at = created_at WHERE moderation_status = 'APPROVED'")
    op.add_column("users", sa.Column("is_moderator", sa.Boolean(), server_default="false", nullable=False))


def downgrade() -> None:
    """Remove Reports, the Moderator flag, and moderation notifications."""
    op.drop_column("users", "is_moderator")
    op.drop_column("reviews", "first_approved_at")
    op.drop_column("photos", "published_at")
    op.drop_constraint("notifications_photo_id_fkey", "notifications", type_="foreignkey")
    op.drop_column("notifications", "reason")
    op.drop_column("notifications", "kind")
    op.drop_column("notifications", "photo_id")
    op.drop_index(op.f("ix_reports_review_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_reporter_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_photo_id"), table_name="reports")
    op.drop_table("reports")
    bind = op.get_bind()
    notification_kind.drop(bind, checkfirst=True)
    report_reason.drop(bind, checkfirst=True)
