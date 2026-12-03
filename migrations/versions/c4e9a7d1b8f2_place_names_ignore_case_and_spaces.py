"""Place names ignore case and spaces.

A Discoverer can't add two Places whose names differ only by case or spacing
("Buffalo Camp" and " buffalo   camp"). Names are stored trimmed with single
spaces, and uniqueness moves from (name, created_by_id) to a unique index on
(lower(name), created_by_id) under the same name, so the API's friendly error
still recognises it.

Existing data: names are cleaned the same way (a name left empty becomes
"Unnamed Place"); where one Discoverer then has clashing names, the oldest
Place keeps its name and later ones get " (2)", " (3)"... appended. Nothing is
merged or deleted; the count renamed is logged.

Revision ID: c4e9a7d1b8f2
Revises: 93973d87c533
Create Date: 2026-12-03 18:00:00.000000

"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e9a7d1b8f2"
down_revision: str | Sequence[str] | None = "93973d87c533"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    """Clean names, rename clashes, and make names unique per Discoverer ignoring case."""
    bind = op.get_bind()
    op.drop_constraint("uq_place_name_creator", "places", type_="unique")  # cleaning names could trip it
    rows = bind.execute(
        sa.text("SELECT id, name, created_by_id FROM places ORDER BY created_by_id, created_at, id")
    ).all()

    # The same cleaning createPlace does (str.split: any whitespace, Unicode included).
    cleaned = {row.id: " ".join(row.name.split()) or "Unnamed Place" for row in rows}
    final: dict = {}
    by_creator: dict = {}
    for row in rows:
        by_creator.setdefault(row.created_by_id, []).append(row.id)
    renamed = 0
    for creator_id, place_ids in by_creator.items():
        if creator_id is None:  # no Discoverer, no uniqueness rule
            final.update({place_id: cleaned[place_id] for place_id in place_ids})
            continue
        # The oldest of each name keeps it; reserve all of those first, so a suffix can't take one.
        claimed: set[str] = set()
        later = []
        for place_id in place_ids:
            key = cleaned[place_id].lower()
            if key in claimed:
                later.append(place_id)
            else:
                claimed.add(key)
                final[place_id] = cleaned[place_id]
        for place_id in later:
            n = 2
            while f"{cleaned[place_id]} ({n})".lower() in claimed:
                n += 1
            final[place_id] = f"{cleaned[place_id]} ({n})"
            claimed.add(final[place_id].lower())
            renamed += 1

    changes = [{"id": row.id, "name": final[row.id]} for row in rows if final[row.id] != row.name]
    if changes:
        bind.execute(sa.text("UPDATE places SET name = :name WHERE id = :id"), changes)
    logger.info("Cleaned %s Place name(s); renamed %s that clashed ignoring case and spaces", len(changes), renamed)
    op.create_index("uq_place_name_creator", "places", [sa.text("lower(name)"), "created_by_id"], unique=True)


def downgrade() -> None:
    """Back to case-sensitive uniqueness (cleaned and renamed names stay as they are)."""
    op.drop_index("uq_place_name_creator", table_name="places")
    op.create_unique_constraint("uq_place_name_creator", "places", ["name", "created_by_id"])
