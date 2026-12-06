"""Review-related Pydantic schemas."""

import uuid
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field, field_validator

from src.models.enums import ModerationStatus, TourismType, UserRole

# REST review endpoints are frozen (CLAUDE.md): the ``Rest*`` models are their
# exact request/response shapes. GraphQL uses the full models that extend them.


class RestCreateReviewInput(BaseModel):
    """Frozen REST payload for submitting a review on an existing place."""

    place_id: uuid.UUID
    safety_score: int = Field(..., ge=1, le=5, description="Safety rating from 1 (avoid) to 5 (very safe)")
    tourism_type: TourismType
    text: str | None = None
    visited_on: date | None = Field(None, description="Day of the visit; defaults to today")

    @field_validator("visited_on")
    @classmethod
    def validate_visited_on(cls, v: date | None) -> date | None:
        """A visit can't have happened in the future.

        One day of slack: reviewers east of the server (Nairobi is UTC+3) reach
        tomorrow's date while it is still today on the server.
        """
        if v is not None and v > date.today() + timedelta(days=1):
            raise ValueError("Visit date cannot be in the future")
        return v


class CreateReviewInput(RestCreateReviewInput):
    """Payload for submitting a review, with optional Aspect Ratings beyond Safety."""

    food_rating: int | None = Field(None, ge=1, le=5)
    cleanliness_rating: int | None = Field(None, ge=1, le=5)
    value_rating: int | None = Field(None, ge=1, le=5)
    accessibility_rating: int | None = Field(None, ge=1, le=5)
    transport_rating: int | None = Field(None, ge=1, le=5)


class RestReviewOut(BaseModel):
    """Frozen REST review representation."""

    id: uuid.UUID
    place_id: uuid.UUID
    author_id: uuid.UUID | None
    author_name: str | None  # always None: only the frozen REST shape has it (GraphQL's authorName loads it)
    role_at_time: UserRole
    safety_score: int
    tourism_type: TourismType
    text: str | None
    visited_on: date
    upvote_count: int
    downvote_count: int
    my_vote: bool | None = None  # True=upvoted, False=downvoted, None=no vote
    created_at: datetime

    model_config = {"from_attributes": True}


class ReviewOut(RestReviewOut):
    """Review representation returned by the GraphQL API."""

    moderation_status: ModerationStatus = ModerationStatus.APPROVED
    moderation_reason: str | None = (
        None  # why it was Rejected / Needs Review; only its author sees non-Approved reviews
    )

    food_rating: int | None = None
    cleanliness_rating: int | None = None
    value_rating: int | None = None
    accessibility_rating: int | None = None
    transport_rating: int | None = None

    @classmethod
    def from_review(cls, review: object, my_vote: bool | None = None) -> "ReviewOut":
        """Map a Review row to its API shape; every column field is copied automatically.

        ``author_name`` stays None here (the frozen REST shape): GraphQL's ``authorName`` loads it, batched.
        """
        copied = {f: getattr(review, f) for f in cls.model_fields if f not in ("author_name", "my_vote")}
        return cls(**copied, author_name=None, my_vote=my_vote)


class VoteInput(BaseModel):
    """Payload for casting or changing a vote on a review."""

    is_upvote: bool
