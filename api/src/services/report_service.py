"""Report service – users flag Reviews and Photos; enough Reports hide one for a Moderator (GLOSSARY.md: Report)."""

import asyncio
import logging
import uuid
from datetime import datetime

from src.models.enums import CheckStage, ModerationStatus, NotificationKind, ReportReason
from src.models.notifications import Notification
from src.models.photos import Photo
from src.models.reviews import Review
from src.moderation.checker import CheckUnavailableError, ContentChecker, Verdict
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository, UploadMissingError
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.services.moderation_service import ModerationService, accusations_to_a_moderator
from src.services.photo_images import UnusableImageError, clean
from src.services.photo_service import PhotoService

# This many Reports from different users hide a Review until a Moderator decides.
HIDE_AT_REPORTS = 3
HIDDEN_BY_REPORTS = "Hidden after Reports, waiting for a Moderator"
# Once the check has looked and left it for a Moderator: a second look has nothing to do.
LEFT_FOR_A_MODERATOR = "Hidden after Reports; the Automated Check left it for a Moderator"
QUEUE_TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)


class ReportService:
    """Records Reports and hides what too many users flag."""

    def __init__(
        self,
        report_repo: ReportRepository,
        review_repo: ReviewRepository,
        moderation: ModerationService,
        photo_repo: PhotoRepository,
        storage: PhotoStorageRepository,
        checker: ContentChecker | None = None,
        notifications: NotificationRepository | None = None,
    ) -> None:
        self._checker = checker
        self._notifications = notifications
        self._reports = report_repo
        self._reviews = review_repo
        self._moderation = moderation
        self._photos = photo_repo
        self._storage = storage

    async def report_review(self, review_id: uuid.UUID, reporter_id: uuid.UUID, reason: ReportReason) -> None:
        """Record ``reporter_id``'s Report of a Review, hiding it at ``HIDE_AT_REPORTS``."""
        review = await self._reviews.get_for_update(review_id)  # Reports arriving together are counted in turn
        if review is None or review.moderation_status is not ModerationStatus.APPROVED:  # only public ones
            await self._reviews.rollback()
            raise ValueError(f"Review {review_id} not found")
        if review.author_id == reporter_id:
            await self._reviews.rollback()
            raise ValueError("You can't report your own Review")
        if not await self._reports.add(reporter_id, review.id, reason):
            await self._reviews.rollback()
            raise ValueError("You've already reported this Review")
        if await self._reports.count_open_on_review(review.id) >= HIDE_AT_REPORTS:
            await self._moderation.hide(review, HIDDEN_BY_REPORTS)  # commits; its ratings stop counting
            await self._queue_look(review_id=review.id)
        else:
            await self._reviews.commit()

    async def _queue_look(self, review_id: uuid.UUID | None = None, photo_id: uuid.UUID | None = None) -> None:
        """Ask the worker for the check's look after Reports; if it can't be queued, a Moderator decides."""
        from src.worker import look_after_reports, look_after_reports_at_photo  # local: the worker imports services

        try:
            if review_id is not None:
                await asyncio.wait_for(look_after_reports.kiq(str(review_id)), QUEUE_TIMEOUT_SECONDS)
            else:
                await asyncio.wait_for(look_after_reports_at_photo.kiq(str(photo_id)), QUEUE_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001 -- it waits in the Moderator Queue
            logger.exception("Could not queue the look after Reports for %s", review_id or photo_id)

    async def look_after_reports(self, review_id: uuid.UUID) -> None:
        """The check looks again at a Review that Reports hid, told their reasons (docs/adr/0006).

        Approve restores it and settles its Reports; anything else leaves it for a Moderator.
        """
        assert self._checker is not None, "looking after Reports needs a ContentChecker"
        review = await self._reviews.get_by_id(review_id)
        if review is None or not _owes_a_look(review) or not review.text:
            await self._reviews.rollback()
            return  # only ratings: nothing for the check to read, a Moderator decides
        text = review.text
        asked_about = await self._reports.open_on_review(review_id)
        await self._reviews.rollback()  # no transaction held open while the check thinks
        try:
            *earlier, last = await self._checker.after_reports(text, [reason for _, reason in asked_about])
            verdict = accusations_to_a_moderator(last)
        except CheckUnavailableError as exc:  # not retried: it is already in the Moderator Queue
            logger.warning("Look after Reports unavailable for review %s; a Moderator decides: %s", review_id, exc)
            return
        # Meanwhile a Moderator may have decided, or a later round of Reports may have hidden it again.
        current = await self._reviews.get_for_update(review_id)
        if current is None or not _owes_a_look(current) or await self._reports.open_on_review(review_id) != asked_about:
            await self._reviews.rollback()
            return
        for stage, look in _stages(earlier, verdict):
            await self._reviews.add_check_verdict(current, stage, look)
        if verdict.outcome is ModerationStatus.APPROVED:
            await self._reports.resolve_for_review(current.id, datetime.utcnow())
            current.restored_by_check_at = datetime.utcnow()
            await self._moderation.approve(current)
        elif verdict.outcome is ModerationStatus.REJECTED:
            await self._reports.resolve_for_review(current.id, datetime.utcnow())
            await self._moderation.reject(current, verdict.reason, by_check_at=datetime.utcnow())
        else:
            await self._reviews.set_moderation(current, ModerationStatus.NEEDS_REVIEW, LEFT_FOR_A_MODERATOR)

    async def report_photo(self, photo_id: uuid.UUID, reporter_id: uuid.UUID, reason: ReportReason) -> None:
        """Record ``reporter_id``'s Report of a Photo; at ``HIDE_AT_REPORTS`` it and its public files are hidden."""
        photo = await self._photos.get_visible_for_update(photo_id)  # Reports arriving together count in turn
        if photo is None:
            await self._photos.rollback()
            raise ValueError(f"Photo {photo_id} not found")
        if photo.author_id == reporter_id:
            await self._photos.rollback()
            raise ValueError("You can't report your own Photo")
        if not await self._reports.add_for_photo(reporter_id, photo.id, reason):
            await self._photos.rollback()
            raise ValueError("You've already reported this Photo")
        hidden = await self._reports.count_open_on_photo(photo.id) >= HIDE_AT_REPORTS
        if hidden:
            await self._photos.set_moderation(photo, ModerationStatus.NEEDS_REVIEW, HIDDEN_BY_REPORTS, commit=False)
        await self._photos.commit()
        # Then its files leave the public bucket (a failed move waits for the sweeper).
        await PhotoService(self._photos, self._reviews, self._storage).sync_files(photo_id=photo.id)
        if hidden:
            await self._queue_look(photo_id=photo.id)

    async def look_after_reports_at_photo(self, photo_id: uuid.UUID) -> None:
        """The check looks again at a Photo that Reports hid, told their reasons (docs/adr/0006).

        Approve restores it (its files go public again) and settles its Reports; anything else leaves it
        for a Moderator.
        """
        assert self._checker is not None, "looking after Reports needs a ContentChecker"
        photo = await self._photos.get_by_id(photo_id)
        if photo is None or not _owes_a_look(photo):
            await self._photos.rollback()
            return
        files_at = photo.files_at
        asked_about = await self._reports.open_on_photo(photo_id)
        await self._photos.rollback()  # no transaction held open while the check thinks
        try:
            image = await asyncio.to_thread(clean, await self._storage.read_cleaned(photo_id, files_at))
        except (UploadMissingError, UnusableImageError) as exc:  # e.g. its files were lost or moved meanwhile
            logger.warning("Photo %s can't be read for its look after Reports; a Moderator decides: %r", photo_id, exc)
            return
        try:
            *earlier, verdict = await self._checker.after_reports_photo(
                image.for_check, "image/jpeg", [reason for _, reason in asked_about]
            )
        except CheckUnavailableError as exc:  # not retried: it is already in the Moderator Queue
            logger.warning("Look after Reports unavailable for photo %s; a Moderator decides: %s", photo_id, exc)
            return
        # Meanwhile a Moderator may have decided, or a later round of Reports may have hidden it again.
        current = await self._photos.get_for_update(photo_id)
        if current is None or not _owes_a_look(current) or await self._reports.open_on_photo(photo_id) != asked_about:
            await self._photos.rollback()
            return
        for stage, look in _stages(earlier, verdict):
            await self._photos.add_check_verdict(current, stage, look)
        if verdict.outcome is ModerationStatus.APPROVED:
            await self._reports.resolve_for_photo(current.id, datetime.utcnow())
            current.restored_by_check_at = datetime.utcnow()
            await self._photos.set_moderation(current, ModerationStatus.APPROVED, None, commit=False)
        elif verdict.outcome is ModerationStatus.REJECTED:
            await self._reports.resolve_for_photo(current.id, datetime.utcnow())
            await self._photos.set_moderation(
                current, ModerationStatus.REJECTED, verdict.reason, commit=False, by_check_at=datetime.utcnow()
            )
            if current.author_id is not None:
                assert self._notifications is not None, "rejecting a Photo needs a NotificationRepository"
                await self._notifications.create(
                    Notification(
                        user_id=current.author_id,
                        place_id=current.place_id,
                        review_id=current.review_id,
                        photo_id=current.id,
                        kind=NotificationKind.PHOTO_REJECTED,
                        reason=verdict.reason,
                    ),
                    commit=False,
                )
        else:
            left = LEFT_FOR_A_MODERATOR
            await self._photos.set_moderation(current, ModerationStatus.NEEDS_REVIEW, left, commit=False)
        await self._photos.commit()
        await PhotoService(self._photos, self._reviews, self._storage).sync_files(photo_id=current.id)


def _stages(earlier: list[Verdict], last: Verdict) -> list[tuple[CheckStage, Verdict]]:
    """Each look after Reports with its stage: the first's, then the second opinions it got (docs/adr/0007)."""
    looks = [*earlier, last]
    return [(CheckStage.AFTER_REPORTS, looks[0])] + [(CheckStage.SECOND_OPINION, look) for look in looks[1:]]


def _owes_a_look(item: Review | Photo) -> bool:
    """Whether Reports hid it and the check has neither looked yet nor restored it before (docs/adr/0006)."""
    return item.moderation_reason == HIDDEN_BY_REPORTS and item.restored_by_check_at is None
