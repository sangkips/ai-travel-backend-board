"""CheckVerdict ORM model: one decision of the Automated Check, kept for Moderators (GLOSSARY.md: Check Verdict)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.enums import CheckStage, ModerationStatus


class CheckVerdict(Base):
    """What the Automated Check decided about one Review or one Photo, at one stage, and why."""

    __tablename__ = "check_verdicts"
    __table_args__ = (
        CheckConstraint("(review_id IS NULL) <> (photo_id IS NULL)", name="ck_check_verdict_review_xor_photo"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=True, index=True
    )
    photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), nullable=True, index=True
    )
    stage: Mapped[CheckStage] = mapped_column(Enum(CheckStage, name="check_stage"), nullable=False)
    outcome: Mapped[ModerationStatus] = mapped_column(Enum(ModerationStatus, name="moderation_status"), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
