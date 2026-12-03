"""Place ORM model.

A place is a named, geolocated point of interest that any user can add.
The creator receives notifications when others leave reviews.
PostGIS ``POINT`` geometry is used for efficient spatial queries.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models.enums import PlaceKind, TourismType

if TYPE_CHECKING:
    from src.models.notifications import Notification
    from src.models.reviews import Review
    from src.models.users import User


class Place(Base):
    """A named location that users can review for safety and tourism type."""

    __tablename__ = "places"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)

    kind: Mapped[PlaceKind] = mapped_column(
        Enum(PlaceKind, name="place_kind"), default=PlaceKind.OTHER, server_default="OTHER", nullable=False
    )

    # PostGIS POINT(lng lat), SRID 4326 (WGS84)
    location: Mapped[Any] = mapped_column(Geometry("POINT", srid=4326), nullable=False)
    # The Cover Photo a Moderator chose; while it isn't visible the automatic rule applies.
    cover_photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("photos.id", ondelete="SET NULL", use_alter=True, name="fk_places_cover_photo_id"),
        nullable=True,
    )
    # A large Place's outline, set by Moderators (GLOSSARY.md: Boundary); suggests Parent Places.
    boundary: Mapped[Any | None] = mapped_column(Geometry("POLYGON", srid=4326), nullable=True)

    # Convenience scalar columns for non-spatial queries / display
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    city: Mapped[str | None] = mapped_column(String, nullable=True)
    country: Mapped[str | None] = mapped_column(String, nullable=True)

    # The Place this one sits inside (e.g. a camp inside a national reserve).
    # Ratings never roll up into the parent (docs/adr/0001).
    parent_place_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("places.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Who added this place (the "discoverer")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Denormalised aggregates – updated on every new review.
    # average_safety_score and safety_rating_count cover only the *counted*
    # ratings (each user's latest Review); total_reviews is the full history.
    average_safety_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    safety_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    total_reviews: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Other Aspects, counted by the same rules as Safety (see ASPECT_COLUMNS)
    food_average: Mapped[float] = mapped_column(Float, default=0.0, server_default="0", nullable=False)
    food_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    cleanliness_average: Mapped[float] = mapped_column(Float, default=0.0, server_default="0", nullable=False)
    cleanliness_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    value_average: Mapped[float] = mapped_column(Float, default=0.0, server_default="0", nullable=False)
    value_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    accessibility_average: Mapped[float] = mapped_column(Float, default=0.0, server_default="0", nullable=False)
    accessibility_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    transport_average: Mapped[float] = mapped_column(Float, default=0.0, server_default="0", nullable=False)
    transport_rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    dominant_tourism_type: Mapped[TourismType | None] = mapped_column(
        Enum(TourismType, name="tourism_type"), nullable=True
    )
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=True
    )

    # Relationships
    created_by: Mapped[User | None] = relationship(back_populates="places", lazy="noload")
    reviews: Mapped[list[Review]] = relationship(back_populates="place", lazy="noload", cascade="all, delete-orphan")
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="place",
        lazy="noload",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        # One name per Discoverer, ignoring case (names are stored trimmed, with single spaces).
        Index("uq_place_name_creator", func.lower(text("name")), "created_by_id", unique=True),
        # Searches measure in metres on geography; the geometry index can't serve those.
        Index("idx_places_location_geography", text("(location::geography)"), postgresql_using="gist"),
    )
