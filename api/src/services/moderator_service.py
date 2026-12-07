"""Moderator service – the queue of content that Needs Review, and Moderators' decisions on it."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from src.models.enums import ModerationStatus, ModeratorDecision, NotificationKind, PhotoFiles, ReportReason
from src.models.notifications import Notification
from src.models.photos import Photo
from src.models.reviews import Review
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository, UploadMissingError
from src.repositories.place_repository import PlaceRepository
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.repositories.user_repository import UserRepository
from src.schemas.check_verdicts import CheckVerdictOut
from src.schemas.photos import PhotoOut
from src.schemas.reviews import ReviewOut
from src.services.moderation_service import OVERTURN_WITHIN, ModerationService
from src.services.photo_images import UnusableImageError
from src.services.photo_service import MAX_PHOTOS_PER_REVIEW, REVIEW_REJECTED, PhotoService, read_and_clean

NOT_A_MODERATOR = "Only Moderators can do that"
OWN_CONTENT = "Another Moderator must decide on your own content"
NOT_OVERTURNABLE = "This {item} wasn't Rejected by the Automated Check in the last 30 days"
REVIEW_STILL_REJECTED = "Its Review is Rejected: overturn that first"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueuedPhoto:
    """A Photo waiting for a Moderator: Report reasons, a short-lived private link to it, and the check's verdicts."""

    photo: PhotoOut
    report_reasons: list[ReportReason]
    view_url: str
    check_verdicts: list[CheckVerdictOut]


@dataclass(frozen=True)
class ModeratorQueue:
    """Everything that Needs Review, oldest first."""

    reviews: list["QueuedReview"]
    photos: list[QueuedPhoto]
    rejected_reviews: list["QueuedReview"]  # Rejected by the Automated Check, which a Moderator may overturn
    rejected_photos: list[QueuedPhoto]


@dataclass(frozen=True)
class QueuedReview:
    """A Review waiting for a Moderator, with the reasons users gave when Reporting it and the check's verdicts."""

    review: ReviewOut
    report_reasons: list[ReportReason]
    check_verdicts: list[CheckVerdictOut]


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
        places: PlaceRepository | None = None,
    ) -> None:
        self._notifications = notifications
        self._places = places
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
        since = datetime.utcnow() - OVERTURN_WITHIN
        rejected = await self._reviews.rejected_by_check_since(since, limit, offset)
        # Photos Rejected with their Review come back with it, so they aren't listed on their own.
        rejected_photos = await self._photos.rejected_by_check_since(since, limit, offset, REVIEW_REJECTED)
        # Each kind's Check Verdicts in one query, for both lists.
        review_verdicts = await self._reviews.check_verdicts_of([r.id for r in reviews + rejected])
        photo_verdicts = await self._photos.check_verdicts_of([p.id for p in photos + rejected_photos])
        return ModeratorQueue(
            reviews=[
                QueuedReview(
                    ReviewOut.from_review(r),
                    review_reasons.get(r.id, []),
                    [CheckVerdictOut.from_verdict(v) for v in review_verdicts[r.id]],
                )
                for r in reviews
            ],
            photos=[
                QueuedPhoto(
                    PhotoOut.from_photo(p),
                    photo_reasons.get(p.id, []),
                    self._storage.moderator_view_url(p.id, p.files_at),
                    [CheckVerdictOut.from_verdict(v) for v in photo_verdicts[p.id]],
                )
                for p in photos
            ],
            rejected_reviews=[
                QueuedReview(
                    ReviewOut.from_review(r), [], [CheckVerdictOut.from_verdict(v) for v in review_verdicts[r.id]]
                )
                for r in rejected
            ],
            rejected_photos=[
                QueuedPhoto(
                    PhotoOut.from_photo(p),
                    [],
                    self._storage.moderator_view_url(p.id, p.files_at),
                    [CheckVerdictOut.from_verdict(v) for v in photo_verdicts[p.id]],
                )
                for p in rejected_photos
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

    async def overturn_review_rejection(self, moderator_id: uuid.UUID, review_id: uuid.UUID) -> ReviewOut:
        """Publish a Review the Automated Check Rejected within ``OVERTURN_WITHIN`` (docs/adr/0006)."""
        await self._require_moderator(moderator_id)
        review = await self._reviews.get_for_update(review_id)
        if review is None or not _overturnable(review, datetime.utcnow()):
            await self._reviews.rollback()
            raise ValueError(NOT_OVERTURNABLE.format(item="Review"))
        if review.author_id == moderator_id:
            await self._reviews.rollback()
            raise ValueError(OWN_CONTENT)
        await self._photo_files().restore_review_photos(review.id)  # committed with the approval
        await self._moderation.approve(review)
        return ReviewOut.from_review(review)

    async def overturn_photo_rejection(self, moderator_id: uuid.UUID, photo_id: uuid.UUID) -> PhotoOut:
        """Publish a Photo the Automated Check Rejected within ``OVERTURN_WITHIN``, from its kept cleaned copy."""
        await self._require_moderator(moderator_id)
        photo = await self._photos.get_for_update(photo_id)
        if (
            photo is None
            or not _overturnable(photo, datetime.utcnow())
            or photo.files_at is PhotoFiles.NONE  # nothing kept to publish
            or photo.moderation_reason == REVIEW_REJECTED  # it comes back with its Review
        ):
            await self._photos.rollback()
            raise ValueError(NOT_OVERTURNABLE.format(item="Photo"))
        review = await self._reviews.get_by_id(photo.review_id)
        if review is not None and review.moderation_status is ModerationStatus.REJECTED:
            await self._photos.rollback()
            raise ValueError(REVIEW_STILL_REJECTED)
        if photo.author_id == moderator_id:
            await self._photos.rollback()
            raise ValueError(OWN_CONTENT)
        # Rejected Photos don't count, so its author may have filled the Review up again meanwhile.
        if await self._photos.count_on_review(photo.review_id) >= MAX_PHOTOS_PER_REVIEW:
            await self._photos.rollback()
            raise ValueError(f"Its Review already has {MAX_PHOTOS_PER_REVIEW} Photos")
        await self._photos.set_moderation(photo, ModerationStatus.APPROVED, None)
        await self._photo_files().sync_files(photo_id=photo.id)  # public if its Review is
        return PhotoOut.from_photo(photo)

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
        files = self._photo_files()
        await files.sync_files(photo_id=photo.id)  # deletes its cleaned files, if any
        if photo.published_at is None:
            await files.delete_originals([photo.id])  # the original, with its EXIF
        return PhotoOut.from_photo(photo)

    async def _publish(self, photo: Photo) -> PhotoOut:
        """Approve a Photo: clean its original if it was never cleaned, then let its files follow its Review.

        Its files go public only while its Review is Approved; otherwise they wait privately under hidden/.
        """
        never_cleaned = photo.published_at is None
        if never_cleaned:
            try:
                cleaned = await read_and_clean(self._storage, photo.id)
            except UnusableImageError as exc:
                await self._photos.rollback()
                raise ValueError(f"This Photo can't be published: {exc.reason}") from exc
            except UploadMissingError as exc:
                await self._photos.rollback()
                raise ValueError("The uploaded original is gone, so this Photo can only be rejected") from exc
            await self._storage.publish(photo.id, cleaned.full, cleaned.thumbnail, cleaned.content_type, hidden=True)
            photo.published_at = datetime.utcnow()
            photo.files_at = PhotoFiles.HIDDEN
        await self._photos.set_moderation(photo, ModerationStatus.APPROVED, None, commit=False)
        await self._photos.commit()
        files = self._photo_files()
        await files.sync_files(photo_id=photo.id)
        if never_cleaned:
            await files.delete_originals([photo.id])
        return PhotoOut.from_photo(photo)

    def _photo_files(self) -> PhotoService:
        return PhotoService(self._photos, self._reviews, self._storage)

    async def set_cover_photo(self, moderator_id: uuid.UUID, place_id: uuid.UUID, photo_id: uuid.UUID | None) -> None:
        """Choose one of a Place's Photos as its Cover, or go back to the automatic one with None."""
        await self._require_moderator(moderator_id)
        if self._places is None:
            raise RuntimeError("choosing Cover Photos needs a PlaceRepository")
        if photo_id is not None:
            photo = await self._photos.get_by_id(photo_id)
            if photo is None or photo.place_id != place_id:
                raise ValueError(f"Photo {photo_id} isn't a Photo of this Place")
        await self._places.set_cover_photo(place_id, photo_id)

    async def _require_moderator(self, user_id: uuid.UUID) -> None:
        await require_moderator(self._users, user_id)


def _overturnable(item: Review | Photo, now: datetime) -> bool:
    """Whether the Automated Check Rejected it recently enough for a Moderator to overturn that."""
    return (
        item.moderation_status is ModerationStatus.REJECTED
        and item.rejected_by_check_at is not None
        and item.rejected_by_check_at >= now - OVERTURN_WITHIN
    )


def _required_reason(decision: ModeratorDecision, reason: str | None) -> str | None:
    """The trimmed reason; a rejection must have one, because its author is told why."""
    reason = (reason or "").strip() or None
    if decision is ModeratorDecision.REJECT and reason is None:
        raise ValueError("Give a reason: the author is told why")
    return reason


async def require_moderator(users: UserRepository, user_id: uuid.UUID) -> None:
    """Raise PermissionError unless ``user_id`` is a Moderator (checked in the DB: tokens don't carry permissions)."""
    if not await is_moderator(users, user_id):
        raise PermissionError(NOT_A_MODERATOR)


async def is_moderator(users: UserRepository, user_id: uuid.UUID) -> bool:
    """Whether ``user_id`` holds the Moderator permission."""
    user = await users.get_by_id(user_id)
    return user is not None and user.is_moderator
