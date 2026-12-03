"""pg_trgm and a geography index for search

Possible Duplicates (GLOSSARY.md) match Place names by trigram similarity.
Searches measure distance in metres on ``location::geography``, which the
geometry GiST index can't serve: this expression index can. No trigram
index: candidates are narrowed by distance or Parent Place before names are
compared.

Revision ID: a7c4e1f9b2d6
Revises: f5a9c3d2e8b4
Create Date: 2026-12-03 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c4e1f9b2d6"
down_revision: str | Sequence[str] | None = "f5a9c3d2e8b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable trigram similarity and index locations as geography."""
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "idx_places_location_geography",
        "places",
        [sa.text("(location::geography)")],
        postgresql_using="gist",
        if_not_exists=True,  # may be pre-built CONCURRENTLY on a big table (docs/deployment.md)
    )


def downgrade() -> None:
    """Drop the geography index. pg_trgm stays: it may have existed before, or be used elsewhere."""
    op.drop_index("idx_places_location_geography", table_name="places")
