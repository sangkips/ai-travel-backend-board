"""aspect ratings, place kind, parent place

Adds the optional Aspect Ratings to reviews (with per-place averages and
counted-ratings), a required Place Kind (existing places become OTHER), and
an optional Parent Place. Existing reviews only rated Safety, so the new
place aggregates start at zero and need no recompute.

Revision ID: d7b2c9e4a1f6
Revises: c4e1a7f3b902
Create Date: 2026-11-30 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7b2c9e4a1f6"
down_revision: str | Sequence[str] | None = "c4e1a7f3b902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPTIONAL_ASPECTS = ("food", "cleanliness", "value", "accessibility", "transport")
PLACE_KINDS = (
    "PARK_RESERVE",
    "CAMP_LODGE",
    "HOTEL",
    "RESTAURANT",
    "BEACH",
    "ATTRACTION",
    "MARKET",
    "VIEWPOINT",
    "OTHER",
)
place_kind = postgresql.ENUM(*PLACE_KINDS, name="place_kind")


def upgrade() -> None:
    """Upgrade schema."""
    for aspect in OPTIONAL_ASPECTS:
        op.add_column("reviews", sa.Column(f"{aspect}_rating", sa.SmallInteger(), nullable=True))
        op.create_check_constraint(f"chk_{aspect}_rating", "reviews", f"{aspect}_rating BETWEEN 1 AND 5")
        op.add_column("places", sa.Column(f"{aspect}_average", sa.Float(), server_default="0", nullable=False))
        op.add_column(
            "places", sa.Column(f"{aspect}_rating_count", sa.Integer(), server_default="0", nullable=False)
        )

    place_kind.create(op.get_bind(), checkfirst=True)
    op.add_column("places", sa.Column("kind", place_kind, server_default="OTHER", nullable=False))

    op.add_column("places", sa.Column("parent_place_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_places_parent_place_id"), "places", ["parent_place_id"], unique=False)
    op.create_foreign_key(
        "places_parent_place_id_fkey", "places", "places", ["parent_place_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("places_parent_place_id_fkey", "places", type_="foreignkey")
    op.drop_index(op.f("ix_places_parent_place_id"), table_name="places")
    op.drop_column("places", "parent_place_id")

    op.drop_column("places", "kind")
    place_kind.drop(op.get_bind(), checkfirst=True)

    for aspect in OPTIONAL_ASPECTS:
        op.drop_column("places", f"{aspect}_rating_count")
        op.drop_column("places", f"{aspect}_average")
        op.drop_constraint(f"chk_{aspect}_rating", "reviews", type_="check")
        op.drop_column("reviews", f"{aspect}_rating")
