"""Report service – users flag Reviews and Photos; enough Reports hide one for a Moderator (GLOSSARY.md: Report)."""

import uuid

from src.models.enums import ModerationStatus, ReportReason
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.services.moderation_service import ModerationService
from src.services.photo_service import PhotoService

# This many Reports from different users hide a Review until a Moderator decides.
HIDE_AT_REPORTS = 3
HIDDEN_BY_REPORTS = "Hidden after Reports, waiting for a Moderator"


class ReportService:
    """Records Reports and hides what too many users flag."""

    def __init__(
        self,
        report_repo: ReportRepository,
        review_repo: ReviewRepository,
        moderation: ModerationService,
        photo_repo: PhotoRepository,
        storage: PhotoStorageRepository,
    ) -> None:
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
        else:
            await self._reviews.commit()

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
        if await self._reports.count_open_on_photo(photo.id) >= HIDE_AT_REPORTS:
            await self._photos.set_moderation(photo, ModerationStatus.NEEDS_REVIEW, HIDDEN_BY_REPORTS, commit=False)
        await self._photos.commit()
        # Then its files leave the public bucket (a failed move waits for the sweeper).
        await PhotoService(self._photos, self._reviews, self._storage).sync_files(photo_id=photo.id)
