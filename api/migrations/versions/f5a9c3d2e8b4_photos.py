"""photos

Adds Photos on Reviews (GLOSSARY.md: Photo). Files live in object storage
(Cloudflare R2); a row tracks the Photo's Moderation Status and the retries
of its Automated Check, like a Review's (docs/adr/0003, 0004).

Revision ID: f5a9c3d2e8b4
Revises: e3f8a2b5c7d1
Create Date: 2026-12-02 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f5a9c3d2e8b4"
down_revision: str | Sequence[str] | None = "e3f8a2b5c7d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Created by e3f8a2b5c7d1 for reviews.
moderation_status = postgresql.ENUM(
    "PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW", name="moderation_status", create_type=False
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "photos",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=False),
        sa.Column("place_id", sa.UUID(), nullable=False),
        sa.Column("author_id", sa.UUID(), nullable=True),
        sa.Column("content_type", sa.String(length=32), nullable=False),
        sa.Column("moderation_status", moderation_status, server_default="PENDING", nullable=False),
        sa.Column("moderation_reason", sa.Text(), nullable=True),
        sa.Column("check_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_check_at", sa.DateTime(), nullable=True),
        sa.Column("checking_until", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["place_id"], ["places.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("review_id", "place_id", "author_id", "moderation_status", "next_check_at", "created_at"):
        op.create_index(op.f(f"ix_photos_{column}"), "photos", [column], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("photos")  # its indexes go with it; the enum type stays for reviews
