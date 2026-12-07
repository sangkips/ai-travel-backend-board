"""Review ORM model.

A review captures a user's safety score and tourism-type classification
for a specific place. The reviewer's role is snapshotted at write time so
it remains accurate even if the user changes their role later.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models.enums import ModerationStatus, TourismType, UserRole

if TYPE_CHECKING:
    from src.models.notifications import Notification
    from src.models.places import Place
    from src.models.users import User
    from src.models.votes import Vote


class Review(Base):
    """A safety-focused review of a place, anchored to the reviewer's role."""

    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    place_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("places.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Snapshot of the reviewer's role at the time of writing
    role_at_time: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role"), nullable=False)

    # Core safety rating (1–5)
    safety_score: Mapped[int] = mapped_column(
        SmallInteger,
        CheckConstraint("safety_score BETWEEN 1 AND 5", name="chk_safety_score"),
        nullable=False,
    )

    # Optional Aspect Ratings (1–5); NULL means the reviewer didn't rate it
    food_rating: Mapped[int | None] = mapped_column(
        SmallInteger, CheckConstraint("food_rating BETWEEN 1 AND 5", name="chk_food_rating"), nullable=True
    )
    cleanliness_rating: Mapped[int | None] = mapped_column(
        SmallInteger,
        CheckConstraint("cleanliness_rating BETWEEN 1 AND 5", name="chk_cleanliness_rating"),
        nullable=True,
    )
    value_rating: Mapped[int | None] = mapped_column(
        SmallInteger, CheckConstraint("value_rating BETWEEN 1 AND 5", name="chk_value_rating"), nullable=True
    )
    accessibility_rating: Mapped[int | None] = mapped_column(
        SmallInteger,
        CheckConstraint("accessibility_rating BETWEEN 1 AND 5", name="chk_accessibility_rating"),
        nullable=True,
    )
    transport_rating: Mapped[int | None] = mapped_column(
        SmallInteger,
        CheckConstraint("transport_rating BETWEEN 1 AND 5", name="chk_transport_rating"),
        nullable=True,
    )

    # Primary tourism classification for this review
    tourism_type: Mapped[TourismType] = mapped_column(Enum(TourismType, name="tourism_type"), nullable=False)

    # The day the reviewer was at the place (defaults to the day they wrote it)
    visited_on: Mapped[date] = mapped_column(Date, default=date.today, nullable=False, index=True)

    # Optional free-text body
    text: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Moderation (docs/adr/0002): nothing is public until APPROVED.
    moderation_status: Mapped[ModerationStatus] = mapped_column(
        Enum(ModerationStatus, name="moderation_status"),
        default=ModerationStatus.PENDING,
        server_default=ModerationStatus.PENDING.value,
        nullable=False,
        index=True,
    )
    moderation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)  # shown to the author
    check_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    checking_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # lease held by a running check
    # Set on first approval; a Review restored by a Moderator keeps it, so its Discoverer isn't told twice.
    first_approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the Automated Check restored it after Reports; it may do so once (docs/adr/0006).
    restored_by_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the Automated Check Rejected it: a Moderator may overturn that for 30 days (docs/adr/0006).
    rejected_by_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)

    # Net reputation signals
    upvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    downvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=True
    )

    # Relationships
    place: Mapped[Place] = relationship(back_populates="reviews", lazy="noload")
    author: Mapped[User | None] = relationship(back_populates="reviews", lazy="noload")
    votes: Mapped[list[Vote]] = relationship(back_populates="review", lazy="noload", cascade="all, delete-orphan")
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="review",
        lazy="noload",
        cascade="all, delete-orphan",
    )
