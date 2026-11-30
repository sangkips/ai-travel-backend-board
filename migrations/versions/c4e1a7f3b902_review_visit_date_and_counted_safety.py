"""review visit date and counted safety ratings

Adds ``reviews.visited_on`` (backfilled from ``created_at``) and
``places.safety_rating_count``, then recomputes each place's safety average
with the new rules: each user's latest visit only, last 12 months unless
fewer than 3 such visits (then all latest visits).

Revision ID: c4e1a7f3b902
Revises: bd6ac512da70
Create Date: 2026-11-23 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e1a7f3b902"
down_revision: str | Sequence[str] | None = "bd6ac512da70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirrors PlaceRepository.refresh_aggregates at the time of writing.
RECOMPUTE_SAFETY = """
WITH latest AS (
    SELECT place_id, safety_score, visited_on,
           row_number() OVER (
               PARTITION BY place_id, coalesce(author_id, id)
               ORDER BY visited_on DESC, created_at DESC, id DESC
           ) AS rn
    FROM reviews
),
agg AS (
    SELECT place_id,
           avg(safety_score) AS all_avg,
           count(*) AS all_count,
           avg(safety_score) FILTER (WHERE visited_on >= current_date - 365) AS recent_avg,
           count(*) FILTER (WHERE visited_on >= current_date - 365) AS recent_count
    FROM latest
    WHERE rn = 1
    GROUP BY place_id
)
UPDATE places p
SET average_safety_score = CASE WHEN agg.recent_count >= 3 THEN agg.recent_avg ELSE agg.all_avg END,
    safety_rating_count = CASE WHEN agg.recent_count >= 3 THEN agg.recent_count ELSE agg.all_count END
FROM agg
WHERE agg.place_id = p.id
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("reviews", sa.Column("visited_on", sa.Date(), nullable=True))
    op.execute("UPDATE reviews SET visited_on = coalesce(created_at::date, current_date)")
    op.alter_column("reviews", "visited_on", nullable=False)
    op.create_index(op.f("ix_reviews_visited_on"), "reviews", ["visited_on"], unique=False)

    op.add_column(
        "places",
        sa.Column("safety_rating_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.execute(RECOMPUTE_SAFETY)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("places", "safety_rating_count")
    op.drop_index(op.f("ix_reviews_visited_on"), table_name="reviews")
    op.drop_column("reviews", "visited_on")
    # Restore the old all-reviews average.
    op.execute(
        "UPDATE places p SET average_safety_score = coalesce("
        "(SELECT avg(safety_score) FROM reviews r WHERE r.place_id = p.id), 0)"
    )
