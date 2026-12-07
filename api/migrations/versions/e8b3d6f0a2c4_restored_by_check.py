"""When the Automated Check restored a Review or Photo after Reports: it may do so once (docs/adr/0006).

Two nullable columns; nothing existing was restored by the check.

Revision ID: e8b3d6f0a2c4
Revises: d7a2c5e9f1b3
Create Date: 2026-12-07 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8b3d6f0a2c4"
down_revision: str | Sequence[str] | None = "d7a2c5e9f1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add restored_by_check_at to reviews and photos."""
    op.add_column("reviews", sa.Column("restored_by_check_at", sa.DateTime(), nullable=True))
    op.add_column("photos", sa.Column("restored_by_check_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Drop restored_by_check_at."""
    op.drop_column("photos", "restored_by_check_at")
    op.drop_column("reviews", "restored_by_check_at")
