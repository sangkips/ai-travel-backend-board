"""Photo service – uploading Photos to Reviews and screening them.

Flow:
  1. requestPhotoUpload creates a PENDING Photo and a presigned URL; the
     client PUTs the original straight to object storage.
  2. confirmPhotoUpload queues ``process_photo`` on the worker.
  3. The worker strips EXIF, makes a thumbnail, runs the Automated Check on
     the cleaned image, keeps it privately if Approved, and deletes the original;
  4. its files go public only while it and its Review are Approved (``sync_files``).
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta

from src.models.enums import CheckStage, ModerationStatus, NotificationKind, PhotoFiles
from src.models.notifications import Notification
from src.models.photos import Photo
from src.moderation.checker import CheckUnavailableError, ContentChecker, Verdict
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository, UploadMissingError
from src.repositories.review_repository import ReviewRepository
from src.schemas.photos import PhotoOut, PhotoUpload
from src.services.moderation_service import CHECK_LEASE, GAVE_UP_REASON, OVERTURN_WITHIN, next_attempt_at
from src.services.photo_images import UNREADABLE, CleanedPhoto, UnusableImageError, clean

logger = logging.getLogger(__name__)

QUEUE_TIMEOUT_SECONDS = 2
# If the queued processing hasn't run by then, the sweeper re-queues it.
PROCESSING_GRACE_PERIOD = timedelta(minutes=2)
# Uploads not confirmed by then are abandoned (their upload links expired long before).
ABANDONED_AFTER = timedelta(hours=1)

PHOTO_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTOS_PER_REVIEW = 10
# R2 can't cap an upload's size in its presigned URL, so the cap is enforced once it has landed.
MAX_PHOTO_BYTES = 10 * 1024 * 1024
TOO_BIG = "Photos can be at most 10 MB"
REVIEW_REJECTED = "Its Review was rejected"


async def read_and_clean(storage: PhotoStorageRepository, photo_id: uuid.UUID) -> CleanedPhoto:
    """Read an uploaded original and clean it; raises UnusableImageError if it can't become a Photo."""
    original = await storage.read_upload(photo_id, MAX_PHOTO_BYTES)
    if len(original) > MAX_PHOTO_BYTES:  # swapped for a bigger file after it was confirmed
        raise UnusableImageError(TOO_BIG)
    return await asyncio.to_thread(clean, original)  # seconds of CPU: keep the loop free


class PhotoService:
    """Moves Photos from upload to their Place's gallery."""

    def __init__(
        self,
        photo_repo: PhotoRepository,
        review_repo: ReviewRepository,
        storage: PhotoStorageRepository,
        checker: ContentChecker | None = None,
        notifications: NotificationRepository | None = None,
    ) -> None:
        self._photos = photo_repo
        self._reviews = review_repo
        self._storage = storage
        self._checker = checker
        self._notifications = notifications

    async def request_upload(self, review_id: uuid.UUID, content_type: str, user_id: uuid.UUID) -> PhotoUpload:
        """Create a Pending Photo on a Review and return where to upload its bytes."""
        if content_type not in PHOTO_CONTENT_TYPES:
            raise ValueError("Photos must be JPEG, PNG or WebP")
        review = await self._reviews.get_by_id(review_id)
        if review is None:
            raise ValueError(f"Review {review_id} not found")
        if review.author_id != user_id:
            raise ValueError("Only the Review's author can add Photos to it")
        if review.moderation_status is ModerationStatus.REJECTED:
            raise ValueError("Photos can't be added to a Rejected Review")
        if await self._photos.count_on_review(review.id) >= MAX_PHOTOS_PER_REVIEW:
            await self._photos.rollback()
            raise ValueError(f"A Review can have at most {MAX_PHOTOS_PER_REVIEW} Photos")
        photo = await self._photos.create(
            Photo(review_id=review.id, place_id=review.place_id, author_id=user_id, content_type=content_type)
        )
        return PhotoUpload(photo_id=photo.id, upload_url=self._storage.upload_url(photo.id, content_type))

    async def confirm_upload(self, photo_id: uuid.UUID, user_id: uuid.UUID) -> PhotoOut:
        """Queue an uploaded Photo for processing; returns it with its current Moderation Status."""
        photo = await self._photos.get_by_id(photo_id)
        if photo is None:
            raise ValueError(f"Photo {photo_id} not found")
        if photo.author_id != user_id:
            raise ValueError("Only the Review's author can add Photos to it")
        if photo.moderation_status is not ModerationStatus.PENDING or photo.next_check_at is not None:
            return PhotoOut.from_photo(photo)  # already confirmed: the worker and sweeper own it now
        size = await self._storage.upload_size(photo.id)
        if size is None:
            raise ValueError("Upload the Photo before confirming it")
        if size == 0 or size > MAX_PHOTO_BYTES:
            await self._storage.delete_upload(photo.id)
            reason = UNREADABLE if size == 0 else TOO_BIG
            # Not rejected if it was cancelled, discarded as abandoned, or confirmed by a concurrent call meanwhile.
            if (
                not await self._photos.reject_unconfirmed(photo.id, reason)
                and await self._photos.get_by_id(photo.id) is None
            ):
                raise ValueError(f"Photo {photo_id} not found")
            return PhotoOut.from_photo(await self._photos.refresh(photo))
        if not await self._photos.mark_confirmed(photo.id, datetime.utcnow() + PROCESSING_GRACE_PERIOD):
            # Discarded as abandoned while we checked the upload, or confirmed by a concurrent call.
            current = await self._photos.get_by_id(photo.id)
            if current is None:
                raise ValueError(f"Photo {photo_id} not found")
            return PhotoOut.from_photo(current)
        from src.worker import process_photo  # local import: the worker imports services

        try:
            await asyncio.wait_for(process_photo.kiq(str(photo.id)), QUEUE_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001
            logger.exception("Could not queue processing for photo %s", photo.id)
        return PhotoOut.from_photo(await self._photos.refresh(photo))

    async def process(self, photo_id: uuid.UUID, now: datetime) -> None:
        """Clean an uploaded Photo, run the Automated Check, and keep it (privately) if Approved.

        If any step fails the Photo stays Pending with a retry scheduled, until
        ``GIVE_UP_AFTER`` has passed; then it Needs Review. The verdict is kept only
        if the Photo is still Pending (its Review may have been Rejected meanwhile).
        Approved files land under hidden/; ``sync_files`` makes them public once
        the Photo and its Review are both Approved.
        """
        photo = await self._photos.claim_for_check(photo_id, now, CHECK_LEASE)
        if photo is None:
            return
        assert self._checker is not None, "processing Photos needs a ContentChecker"
        try:
            kept, verdict, cleaned = await self._screen(photo)
            applied = await self._apply_verdict(photo_id, kept, verdict, cleaned, now)
        except Exception as exc:  # noqa: BLE001 -- any failure is retried; the 24h hand-off bounds it
            if isinstance(exc, CheckUnavailableError):  # retried; logged so a bad setting doesn't fail in silence
                logger.warning("Automated Check unavailable for photo %s, will retry: %s", photo_id, exc)
            else:
                logger.exception("Processing failed unexpectedly for photo %s", photo_id)
            await self._photos.rollback()
            await self._record_failure_if_pending(photo_id, now)
            return
        if not applied:
            return
        await self.sync_files(photo_id=photo_id)
        if verdict.outcome is not ModerationStatus.NEEDS_REVIEW:  # a Moderator will need the (private) original
            await self.delete_originals([photo_id])

    async def _apply_verdict(
        self,
        photo_id: uuid.UUID,
        kept: list[tuple[CheckStage, Verdict]],
        verdict: Verdict,
        cleaned: CleanedPhoto | None,
        now: datetime,
    ) -> bool:
        """Record the verdict (and keep Approved files privately) if the Photo is still Pending; commits."""
        photo = await self._photos.get_for_update(photo_id)
        if photo is None or photo.moderation_status is not ModerationStatus.PENDING:
            await self._photos.rollback()  # decided while we checked (e.g. its Review was Rejected)
            return False
        for stage, given in kept:  # kept for Moderators, committed with the decision
            await self._photos.add_check_verdict(photo, stage, given)
        if verdict.outcome in (ModerationStatus.APPROVED, ModerationStatus.REJECTED) and cleaned is not None:
            # Kept privately: Approved ones until their Review is public; Rejected ones in case a Moderator
            # overturns that (docs/adr/0006).
            await self._storage.publish(photo.id, cleaned.full, cleaned.thumbnail, cleaned.content_type, hidden=True)
            photo.published_at = now
            photo.files_at = PhotoFiles.HIDDEN
        kept_for_overturning = now if cleaned is not None else None  # an unusable image has nothing to keep
        await self._photos.set_moderation(
            photo, verdict.outcome, verdict.reason, commit=False, by_check_at=kept_for_overturning
        )
        if verdict.outcome is ModerationStatus.REJECTED and photo.author_id is not None:
            if self._notifications is None:
                raise RuntimeError("processing Photos needs a NotificationRepository")
            await self._notifications.create(  # committed with the verdict
                Notification(
                    user_id=photo.author_id,
                    place_id=photo.place_id,
                    review_id=photo.review_id,
                    photo_id=photo.id,
                    kind=NotificationKind.PHOTO_REJECTED,
                    reason=verdict.reason,
                ),
                commit=False,
            )
        await self._photos.commit()
        return True

    async def _record_failure_if_pending(self, photo_id: uuid.UUID, now: datetime) -> None:
        """Schedule a retry (or hand over after 24h), unless the Photo was decided meanwhile."""
        photo = await self._photos.get_for_update(photo_id)
        if photo is None or photo.moderation_status is not ModerationStatus.PENDING:
            await self._photos.commit()  # nothing to record; releases the lock
            return
        await self._record_failure(photo, now)

    async def _screen(self, photo: Photo) -> tuple[list[tuple[CheckStage, Verdict]], Verdict, CleanedPhoto | None]:
        """Clean the upload and run the Automated Check on it, with a second opinion if it can't decide.

        Returns the Check Verdicts to keep (all but a plain first approval), the one to apply, and the cleaned files.
        """
        assert self._checker is not None
        try:
            cleaned = await read_and_clean(self._storage, photo.id)
        except UnusableImageError as exc:
            unusable = Verdict(ModerationStatus.REJECTED, exc.reason)
            return [(CheckStage.FIRST_CHECK, unusable)], unusable, None
        first = await self._checker.check_photo(cleaned.for_check, "image/jpeg")
        if first.outcome is ModerationStatus.APPROVED:
            return [], first, cleaned
        if first.outcome is not ModerationStatus.NEEDS_REVIEW:
            return [(CheckStage.FIRST_CHECK, first)], first, cleaned
        second = await self._checker.second_opinion_photo(cleaned.for_check, "image/jpeg", first)
        return [(CheckStage.FIRST_CHECK, first), (CheckStage.SECOND_OPINION, second)], second, cleaned

    async def _record_failure(self, photo: Photo, now: datetime) -> None:
        retry_at = next_attempt_at(photo.created_at, photo.check_attempts + 1, now)
        if retry_at is None:
            gave_up = Verdict(ModerationStatus.NEEDS_REVIEW, GAVE_UP_REASON)
            await self._photos.add_check_verdict(photo, CheckStage.FIRST_CHECK, gave_up)
            await self._photos.set_moderation(photo, gave_up.outcome, gave_up.reason)
        else:
            await self._photos.schedule_retry(photo, photo.check_attempts + 1, retry_at)

    async def reject_review_photos(self, review_id: uuid.UUID, by_check_at: datetime | None = None) -> list[uuid.UUID]:
        """Reject a Rejected Review's Photos, in the caller's transaction.

        If the Automated Check Rejected the Review (``by_check_at``), its Approved Photos keep their files
        privately, to come back if a Moderator overturns that. Returns the ids of those never cleaned, whose
        originals ``delete_originals`` should remove after commit.
        """
        never_cleaned = []
        for photo in await self._photos.lock_not_rejected_on_review(review_id):
            kept = by_check_at if photo.moderation_status is ModerationStatus.APPROVED else None
            await self._photos.set_moderation(
                photo, ModerationStatus.REJECTED, REVIEW_REJECTED, commit=False, by_check_at=kept
            )
            if photo.published_at is None:
                never_cleaned.append(photo.id)
        return never_cleaned

    async def restore_review_photos(self, review_id: uuid.UUID) -> None:
        """Approve again, in the caller's transaction, the Photos kept when the check Rejected their Review."""
        await self._photos.approve_kept_with_review(review_id, REVIEW_REJECTED)

    async def mark_review_files_due(self, review_id: uuid.UUID) -> None:
        """Note, in the caller's transaction, that a Review's status changed, so its Photos' files may move."""
        await self._photos.mark_review_files_due(review_id)

    async def delete_originals(self, photo_ids: list[uuid.UUID]) -> None:
        """Delete uploaded originals (they carry EXIF); best effort, the bucket's lifecycle rule is the backstop."""
        for photo_id in photo_ids:
            try:
                await self._storage.delete_upload(photo_id)
            except Exception:  # noqa: BLE001
                logger.exception("Could not delete the original of photo %s", photo_id)

    async def sync_files(
        self,
        limit: int = 100,
        review_id: uuid.UUID | None = None,
        photo_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> int:
        """Move due Photos' files to where they belong, one Photo per transaction; returns how many moved.

        A Photo's files are public only while it and its Review are Approved, hidden while it may still
        be, and deleted once it is Rejected. A failed move stays due for the next sweep.
        """
        moved = 0
        for due_id in await self._photos.files_due(limit, review_id=review_id, photo_id=photo_id):
            locked = await self._photos.lock_files_due(due_id)
            if locked is None:
                continue  # another worker has it, or it's done
            photo, review_status = locked
            target = files_belong(photo, review_status, now or datetime.utcnow())
            try:
                if target is not photo.files_at:
                    await self._storage.move_files(photo.id, target)
            except UploadMissingError:
                logger.warning("Files of photo %s are missing; recording it has none", photo.id)
                target = PhotoFiles.NONE
            except Exception:  # noqa: BLE001 -- stays due; the sweeper retries
                logger.exception("Could not move the files of photo %s", photo.id)
                # Nothing changed: commit just releases the lock (a rollback would expire the caller's objects).
                await self._photos.commit()
                continue
            await self._photos.files_moved(photo, target)
            moved += 1
        return moved

    async def delete_expired_rejections(self, now: datetime) -> int:
        """Delete the cleaned files kept for Photos the check Rejected more than ``OVERTURN_WITHIN`` ago."""
        await self._photos.mark_expired_rejections_due(now - OVERTURN_WITHIN)
        deleted = 0
        while moved := await self.sync_files(now=now):
            deleted += moved
        return deleted

    async def due_for_check(self, now: datetime, limit: int = 100) -> list[uuid.UUID]:
        """Pending Photos whose check is due."""
        return await self._photos.get_pending_due(now, limit)

    async def galleries(self, place_ids: list[uuid.UUID], limit: int) -> dict[uuid.UUID, list[PhotoOut]]:
        """Each Place's ``limit`` newest visible Photos, batched."""
        found = await self._photos.gallery_of(place_ids, limit)
        return {place_id: [PhotoOut.from_photo(p) for p in photos] for place_id, photos in found.items()}

    async def covers(self, place_ids: list[uuid.UUID]) -> dict[uuid.UUID, PhotoOut]:
        """Each Place's cover photo (Places without one are left out), batched."""
        return {place_id: PhotoOut.from_photo(p) for place_id, p in (await self._photos.covers_of(place_ids)).items()}

    async def on_reviews(
        self, review_ids: list[uuid.UUID], viewer_id: uuid.UUID | None
    ) -> dict[uuid.UUID, list[PhotoOut]]:
        """Each Review's Photos as ``viewer_id`` may see them, batched."""
        found = await self._photos.on_reviews(review_ids, viewer_id)
        return {review_id: [PhotoOut.from_photo(p) for p in photos] for review_id, photos in found.items()}

    async def cancel_upload(self, photo_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Drop a Photo whose upload failed, and anything uploaded for it; True if it was dropped.

        Only while its upload is unconfirmed: a confirmed Photo keeps counting toward the Review's 10.
        """
        photo = await self._photos.get_by_id(photo_id)
        if photo is None:
            return False  # already gone (cancelled, or discarded as abandoned)
        if photo.author_id != user_id:
            raise ValueError("Only the Photo's author can cancel its upload")
        if not await self._photos.delete_upload_request(photo_id):
            return False
        try:
            await self._storage.delete_uploads([photo_id])
        except Exception:  # noqa: BLE001
            # The Photo is gone either way; the incoming bucket's lifecycle rule removes a leftover upload.
            logger.exception("Could not delete the upload of cancelled photo %s", photo_id)
        return True

    async def discard_abandoned(self, now: datetime) -> int:
        """Delete Photos whose upload was never confirmed, and anything uploaded for them; return how many."""
        photo_ids = await self._photos.delete_unconfirmed(now - ABANDONED_AFTER)
        if photo_ids:
            await self._storage.delete_uploads(photo_ids)
        return len(photo_ids)


def files_belong(photo: Photo, review_status: ModerationStatus, now: datetime) -> PhotoFiles:
    """Where a Photo's cleaned files belong, given its and its Review's Moderation Status.

    A Photo the Automated Check Rejected keeps them privately while a Moderator may overturn that.
    """
    if photo.published_at is None:
        return PhotoFiles.NONE
    if photo.moderation_status is ModerationStatus.REJECTED:
        overturnable = photo.rejected_by_check_at is not None and photo.rejected_by_check_at >= now - OVERTURN_WITHIN
        return PhotoFiles.HIDDEN if overturnable else PhotoFiles.NONE
    if photo.moderation_status is ModerationStatus.APPROVED and review_status is ModerationStatus.APPROVED:
        return PhotoFiles.PUBLIC
    return PhotoFiles.HIDDEN
