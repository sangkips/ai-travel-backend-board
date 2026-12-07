"""When the Automated Check Rejected a Review or Photo: Moderators may overturn it for 30 days (docs/adr/0006).

Two nullable, indexed columns. Rejections made before this have no time recorded, so they can't be overturned.

Revision ID: f1c4a8e2b7d5
Revises: e8b3d6f0a2c4
Create Date: 2026-12-07 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1c4a8e2b7d5"
down_revision: str | Sequence[str] | None = "e8b3d6f0a2c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add rejected_by_check_at to reviews and photos."""
    for table in ("reviews", "photos"):
        op.add_column(table, sa.Column("rejected_by_check_at", sa.DateTime(), nullable=True))
        op.create_index(op.f(f"ix_{table}_rejected_by_check_at"), table, ["rejected_by_check_at"], unique=False)


def downgrade() -> None:
    """Drop rejected_by_check_at."""
    for table in ("photos", "reviews"):
        op.drop_index(op.f(f"ix_{table}_rejected_by_check_at"), table_name=table)
        op.drop_column(table, "rejected_by_check_at")
