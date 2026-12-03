"""Notification-related Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from src.models.enums import NotificationKind, UserRole


class NotificationOut(BaseModel):
    """In-app notification: a Review of your Place was published, or your Review was Rejected (and why)."""

    id: uuid.UUID
    kind: NotificationKind
    reason: str | None
    place_id: uuid.UUID
    place_name: str | None  # Eagerly joined in the repository
    review_id: uuid.UUID
    photo_id: uuid.UUID | None
    reviewer_role: UserRole | None  # Snapshot from the triggering review
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}
