"""Photo ORM model.

A Photo belongs to one Review and shows in its Place's gallery once it is
Approved. Its files live in object storage under keys derived from its id
(see ``PhotoStorageRepository``); the row records what the Photo is owed.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.enums import ModerationStatus, PhotoFiles


class Photo(Base):
    """An image a reviewer took at a Place, attached to their Review."""

    __tablename__ = "photos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Copied from the Review so a Place's gallery is one indexed lookup.
    place_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("places.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    moderation_status: Mapped[ModerationStatus] = mapped_column(
        Enum(ModerationStatus, name="moderation_status"),
        default=ModerationStatus.PENDING,
        server_default=ModerationStatus.PENDING.value,
        nullable=False,
        index=True,
    )
    moderation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)  # shown to the author
    # Retries of the Automated Check, as for Reviews (docs/adr/0003).
    check_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    checking_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # lease held by a running job
    # Set once its cleaned files first went public; hidden Photos keep them privately under hidden/.
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the Automated Check restored it after Reports; it may do so once (docs/adr/0006).
    restored_by_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the Automated Check Rejected it: a Moderator may overturn that for 30 days (docs/adr/0006).
    rejected_by_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # Where its cleaned files are, and whether that may no longer match where they belong (public only
    # while it and its Review are Approved). Decisions set files_due; PhotoService.sync_files moves them.
    files_at: Mapped[PhotoFiles] = mapped_column(
        Enum(PhotoFiles, name="photo_files"), default=PhotoFiles.NONE, server_default="NONE", nullable=False
    )
    files_due: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
