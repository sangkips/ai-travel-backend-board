"""Review-related Pydantic schemas."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from src.models.enums import TourismType, UserRole


class CreateReviewInput(BaseModel):
    """Payload for submitting a review on an existing place."""

    place_id: uuid.UUID
    safety_score: int = Field(..., ge=1, le=5, description="Safety rating from 1 (avoid) to 5 (very safe)")
    tourism_type: TourismType
    text: str | None = None
    visited_on: date | None = Field(None, description="Day of the visit; defaults to today")
    food_rating: int | None = Field(None, ge=1, le=5)
    cleanliness_rating: int | None = Field(None, ge=1, le=5)
    value_rating: int | None = Field(None, ge=1, le=5)
    accessibility_rating: int | None = Field(None, ge=1, le=5)
    transport_rating: int | None = Field(None, ge=1, le=5)

    @field_validator("visited_on")
    @classmethod
    def validate_visited_on(cls, v: date | None) -> date | None:
        """A visit can't have happened in the future."""
        if v is not None and v > date.today():
            raise ValueError("Visit date cannot be in the future")
        return v


class ReviewOut(BaseModel):
    """Review representation returned in API responses."""

    id: uuid.UUID
    place_id: uuid.UUID
    author_id: uuid.UUID | None
    author_name: str | None
    role_at_time: UserRole
    safety_score: int
    tourism_type: TourismType
    text: str | None
    visited_on: date
    food_rating: int | None = None
    cleanliness_rating: int | None = None
    value_rating: int | None = None
    accessibility_rating: int | None = None
    transport_rating: int | None = None
    upvote_count: int
    downvote_count: int
    my_vote: bool | None = None  # True=upvoted, False=downvoted, None=no vote
    created_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_review(cls, review: object, my_vote: bool | None = None) -> "ReviewOut":
        """Map a Review row to its API shape; every column field is copied automatically.

        ``author_name`` is populated by a join in v2.
        """
        copied = {f: getattr(review, f) for f in cls.model_fields if f not in ("author_name", "my_vote")}
        return cls(**copied, author_name=None, my_vote=my_vote)


class VoteInput(BaseModel):
    """Payload for casting or changing a vote on a review."""

    is_upvote: bool
