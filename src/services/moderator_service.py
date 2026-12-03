"""Moderator service – the queue of content that Needs Review, and Moderators' decisions on it."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from src.models.enums import ModerationStatus, ModeratorDecision, NotificationKind, ReportReason
from src.models.notifications import Notification
from src.models.photos import Photo
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository, UploadMissingError
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.repositories.user_repository import UserRepository
from src.schemas.photos import PhotoOut
from src.schemas.reviews import ReviewOut
from src.services.moderation_service import ModerationService
from src.services.photo_images import UnusableImageError
from src.services.photo_service import read_and_clean

NOT_A_MODERATOR = "Only Moderators can do that"
OWN_CONTENT = "Another Moderator must decide on your own content"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueuedPhoto:
    """A Photo waiting for a Moderator: Report reasons, and a short-lived private link to look at it."""

    photo: PhotoOut
    report_reasons: list[ReportReason]
    view_url: str


@dataclass(frozen=True)
class ModeratorQueue:
    """Everything that Needs Review, oldest first."""

    reviews: list["QueuedReview"]
    photos: list[QueuedPhoto]


@dataclass(frozen=True)
class QueuedReview:
    """A Review waiting for a Moderator, with the reasons users gave when Reporting it."""

    review: ReviewOut
    report_reasons: list[ReportReason]


class ModeratorService:
    """What only Moderators may see and do."""

    def __init__(
        self,
        users: UserRepository,
        reviews: ReviewRepository,
        reports: ReportRepository,
        moderation: ModerationService,
        photos: PhotoRepository,
        storage: PhotoStorageRepository,
        notifications: NotificationRepository,
    ) -> None:
        self._notifications = notifications
        self._users = users
        self._reviews = reviews
        self._reports = reports
        self._photos = photos
        self._storage = storage
        self._moderation = moderation

    async def queue(self, moderator_id: uuid.UUID, limit: int, offset: int) -> ModeratorQueue:
        """Reviews and Photos that Need Review, oldest first (each list paged by ``limit``/``offset``)."""
        await self._require_moderator(moderator_id)
        reviews = await self._reviews.needing_review(limit, offset)
        review_reasons = await self._reports.reasons_for_reviews([r.id for r in reviews])
        photos = await self._photos.needing_review(limit, offset)
        photo_reasons = await self._reports.reasons_for_photos([p.id for p in photos])
        return ModeratorQueue(
            reviews=[QueuedReview(ReviewOut.from_review(r), review_reasons.get(r.id, [])) for r in reviews],
            photos=[
                QueuedPhoto(
                    PhotoOut.from_photo(p),
                    photo_reasons.get(p.id, []),
                    self._storage.moderator_view_url(p.id, published=p.published_at is not None),
                )
                for p in photos
            ],
        )

    async def decide_review(
        self, moderator_id: uuid.UUID, review_id: uuid.UUID, decision: ModeratorDecision, reason: str | None
    ) -> ReviewOut:
        """Publish (or restore) a Review that Needs Review, or Reject it."""
        await self._require_moderator(moderator_id)
        reason = _required_reason(decision, reason)
        review = await self._reviews.get_for_update(review_id)
        if review is None or review.moderation_status is not ModerationStatus.NEEDS_REVIEW:
            await self._reviews.rollback()
            raise ValueError(f"Review {review_id} isn't waiting for a Moderator")
        if review.author_id == moderator_id:
            await self._reviews.rollback()
            raise ValueError(OWN_CONTENT)
        await self._reports.resolve_for_review(review.id, datetime.utcnow())  # committed with the decision
        if decision is ModeratorDecision.APPROVE:
            await self._moderation.approve(review)
        else:
            await self._moderation.reject(review, reason)
        return ReviewOut.from_review(review)

    async def decide_photo(
        self, moderator_id: uuid.UUID, photo_id: uuid.UUID, decision: ModeratorDecision, reason: str | None
    ) -> PhotoOut:
        """Publish (or restore) a Photo that Needs Review, or Reject it."""
        await self._require_moderator(moderator_id)
        reason = _required_reason(decision, reason)
        photo = await self._photos.get_for_update(photo_id)
        if photo is None or photo.moderation_status is not ModerationStatus.NEEDS_REVIEW:
            await self._photos.rollback()
            raise ValueError(f"Photo {photo_id} isn't waiting for a Moderator")
        if photo.author_id == moderator_id:
            await self._photos.rollback()
            raise ValueError(OWN_CONTENT)
        await self._reports.resolve_for_photo(photo.id, datetime.utcnow())
        if decision is ModeratorDecision.APPROVE:
            return await self._publish(photo)
        await self._photos.set_moderation(photo, ModerationStatus.REJECTED, reason, commit=False)
        if photo.author_id is not None:
            await self._notifications.create(
                Notification(
                    user_id=photo.author_id,
                    place_id=photo.place_id,
                    review_id=photo.review_id,
                    photo_id=photo.id,
                    kind=NotificationKind.PHOTO_REJECTED,
                    reason=reason,
                ),
                commit=False,
            )
        await self._photos.commit()
        try:  # the decision stands; a stray private file is left to the bucket's lifecycle rule
            if photo.published_at is None:
                await self._storage.delete_upload(photo.id)  # the original, with its EXIF
            else:
                await self._storage.delete_hidden(photo.id)
        except Exception:  # noqa: BLE001
            logger.exception("Could not delete the private files of photo %s", photo.id)
        return PhotoOut.from_photo(photo)

    async def _publish(self, photo: Photo) -> PhotoOut:
        """Make an approved Photo public: restore its hidden files, or clean and publish its original."""
        never_published = photo.published_at is None
        await self._photos.set_moderation(photo, ModerationStatus.APPROVED, None, commit=False)
        # Files first: if storage fails, nothing is committed and the Moderator can try again.
        if never_published:
            try:
                cleaned = await read_and_clean(self._storage, photo.id)
            except UnusableImageError as exc:
                await self._photos.rollback()
                raise ValueError(f"This Photo can't be published: {exc.reason}") from exc
            except UploadMissingError as exc:
                await self._photos.rollback()
                raise ValueError("The uploaded original is gone, so this Photo can only be rejected") from exc
            await self._storage.publish(photo.id, cleaned.full, cleaned.thumbnail, cleaned.content_type)
            photo.published_at = datetime.utcnow()
        else:
            await self._storage.restore(photo.id)
        await self._photos.commit()
        if never_published:
            try:  # the original still carries its EXIF; the bucket's lifecycle rule is the backstop
                await self._storage.delete_upload(photo.id)
            except Exception:  # noqa: BLE001
                logger.exception("Could not delete the original of photo %s", photo.id)
        return PhotoOut.from_photo(photo)

    async def _require_moderator(self, user_id: uuid.UUID) -> None:
        """Raise unless ``user_id`` is a Moderator (checked in the DB: tokens don't carry permissions)."""
        user = await self._users.get_by_id(user_id)
        if user is None or not user.is_moderator:
            raise PermissionError(NOT_A_MODERATOR)


def _required_reason(decision: ModeratorDecision, reason: str | None) -> str | None:
    """The trimmed reason; a rejection must have one, because its author is told why."""
    reason = (reason or "").strip() or None
    if decision is ModeratorDecision.REJECT and reason is None:
        raise ValueError("Give a reason: the author is told why")
    return reason
