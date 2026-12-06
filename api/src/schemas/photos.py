"""Photo schemas returned by the service layer."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from src.models.enums import ModerationStatus, PhotoFiles
from src.models.photos import Photo
from src.repositories.photo_storage_repository import public_url, thumbnail_url


class PhotoOut(BaseModel):
    """A Photo as clients see it; the URLs only serve files once it is Approved."""

    id: uuid.UUID
    review_id: uuid.UUID
    place_id: uuid.UUID
    url: str
    thumbnail_url: str
    moderation_status: ModerationStatus
    moderation_reason: str | None
    is_published: bool
    created_at: datetime

    @classmethod
    def from_photo(cls, photo: Photo) -> "PhotoOut":
        """Build from the ORM row."""
        return cls(
            id=photo.id,
            review_id=photo.review_id,
            place_id=photo.place_id,
            url=public_url(photo.id),
            thumbnail_url=thumbnail_url(photo.id),
            moderation_status=photo.moderation_status,
            moderation_reason=photo.moderation_reason,
            is_published=photo.files_at is PhotoFiles.PUBLIC,
            created_at=photo.created_at,
        )


class PhotoUpload(BaseModel):
    """Where a client PUTs a Photo's bytes, then calls confirmPhotoUpload."""

    photo_id: uuid.UUID
    upload_url: str
