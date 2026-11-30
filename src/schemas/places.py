"""Place-related Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, field_validator

from src.models.aspects import ASPECT_COLUMNS
from src.models.enums import Aspect, PlaceKind, SafetyLabel, TourismType


class CreatePlaceInput(BaseModel):
    """Payload for adding a new place to the map."""

    name: str
    lat: float
    lng: float
    kind: PlaceKind = PlaceKind.OTHER  # GraphQL requires it; frozen REST clients get OTHER
    parent_place_id: uuid.UUID | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None

    @field_validator("lat")
    @classmethod
    def validate_lat(cls, v: float) -> float:
        """Latitude must be in range [-90, 90]."""
        if not (-90 <= v <= 90):
            raise ValueError("Latitude must be between -90 and 90")
        return v

    @field_validator("lng")
    @classmethod
    def validate_lng(cls, v: float) -> float:
        """Longitude must be in range [-180, 180]."""
        if not (-180 <= v <= 180):
            raise ValueError("Longitude must be between -180 and 180")
        return v


class AspectSummary(BaseModel):
    """A place's standing in one Aspect; ``average`` is None until enough people rated it."""

    aspect: Aspect
    average: float | None
    rating_count: int


class ChildSafetySummary(BaseModel):
    """How many of a place's Child Places carry each Safety Label."""

    safe: int = 0
    caution: int = 0
    avoid: int = 0
    unrated: int = 0


class PlaceListItem(BaseModel):
    """Lightweight place representation used in list/nearby responses."""

    id: uuid.UUID
    name: str
    kind: PlaceKind
    lat: float
    lng: float
    city: str | None
    country: str | None
    average_safety_score: float
    safety_label: SafetyLabel
    total_reviews: int
    aspects: list[AspectSummary]
    parent_place_id: uuid.UUID | None
    dominant_tourism_type: TourismType | None
    distance_km: float | None = None  # Only set in nearby queries
    created_at: datetime

    model_config = {"from_attributes": True}


class PlaceOut(PlaceListItem):
    """Full place representation including discoverer info."""

    address: str | None
    created_by_id: uuid.UUID | None
    last_review_at: datetime | None
    is_discovered_by_me: bool = False  # Set in the service layer


MIN_ASPECT_RATINGS = 3


def compute_safety_label(avg: float, rating_count: int) -> SafetyLabel:
    """Derive a traffic-light safety label from a place's counted Safety ratings.

    A place stays Unrated until it has at least ``MIN_ASPECT_RATINGS`` ratings.
    """
    if rating_count < MIN_ASPECT_RATINGS:
        return SafetyLabel.UNRATED
    if avg >= 4.0:
        return SafetyLabel.SAFE
    if avg >= 2.5:
        return SafetyLabel.CAUTION
    return SafetyLabel.AVOID


def summarise_aspects(place: object) -> list[AspectSummary]:
    """Build every Aspect's summary from a place's stored aggregate columns."""
    summaries = []
    for aspect, columns in ASPECT_COLUMNS.items():
        count = getattr(place, columns.place_rating_count)
        average = getattr(place, columns.place_average) if count >= MIN_ASPECT_RATINGS else None
        summaries.append(AspectSummary(aspect=aspect, average=average, rating_count=count))
    return summaries
