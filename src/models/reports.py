"""Report ORM model: a user's flag that a Review or Photo is inappropriate (see GLOSSARY.md: Report)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.enums import ReportReason


class Report(Base):
    """One user's Report of one Review or one Photo."""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("reporter_id", "review_id", name="uq_report_reporter_review"),
        UniqueConstraint("reporter_id", "photo_id", name="uq_report_reporter_photo"),
        CheckConstraint("(review_id IS NULL) <> (photo_id IS NULL)", name="ck_report_review_xor_photo"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=True, index=True
    )
    photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), nullable=True, index=True
    )
    reason: Mapped[ReportReason] = mapped_column(Enum(ReportReason, name="report_reason"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    # Set when a Moderator decides on the Review; settled Reports no longer count toward hiding it.
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
