"""Photo repository – all DB access for the photos table."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.check_verdicts import CheckVerdict
from src.models.enums import CheckStage, ModerationStatus, PhotoFiles
from src.models.photos import Photo
from src.models.places import Place
from src.models.reviews import Review
from src.moderation.checker import Verdict


class PhotoRepository:
    """Data-access layer for Photo records."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, photo: Photo) -> Photo:
        """Persist a new Photo."""
        self.db.add(photo)
        await self.db.commit()
        await self.db.refresh(photo)
        return photo

    async def rollback(self) -> None:
        """Abandon the current transaction (releasing any lock it holds)."""
        await self.db.rollback()

    async def get_by_id(self, photo_id: uuid.UUID) -> Photo | None:
        """Return a Photo by primary key, or None."""
        return (await self.db.execute(select(Photo).where(Photo.id == photo_id))).scalar_one_or_none()

    async def count_on_review(self, review_id: uuid.UUID) -> int:
        """How many Photos a Review has (Rejected ones don't count), locking the Review until the transaction ends.

        The lock makes concurrent uploads to one Review take turns, so they
        can't all see room under the limit.
        """
        await self.db.execute(select(Review.id).where(Review.id == review_id).with_for_update())
        counted = select(func.count()).where(
            Photo.review_id == review_id, Photo.moderation_status != ModerationStatus.REJECTED
        )
        return (await self.db.execute(counted)).scalar_one()

    async def refresh(self, photo: Photo) -> Photo:
        """Reload a Photo's columns (e.g. after the worker changed it)."""
        await self.db.refresh(photo)
        return photo

    async def set_moderation(
        self,
        photo: Photo,
        status: ModerationStatus,
        reason: str | None,
        commit: bool = True,
        by_check_at: datetime | None = None,
    ) -> None:
        """Record a Photo's Moderation Status and the reason shown to its author.

        ``by_check_at``: when the Automated Check Rejected it (a Moderator may overturn that, and its files
        are kept meanwhile); any other decision clears it.
        """
        photo.moderation_status = status
        photo.moderation_reason = reason
        photo.rejected_by_check_at = by_check_at if status is ModerationStatus.REJECTED else None
        photo.next_check_at = None
        photo.checking_until = None
        photo.files_due = True  # where its files belong may have changed
        if commit:
            await self.db.commit()
        else:
            await self.db.flush()

    async def reject_unconfirmed(self, photo_id: uuid.UUID, reason: str) -> bool:
        """Reject a Photo at confirm (its upload unusable); False if it's gone or was confirmed meanwhile.

        Conditional, like ``mark_confirmed``, so it can't race a cancel or the hourly cleanup.
        """
        updated = await self.db.execute(
            update(Photo)
            .where(
                Photo.id == photo_id,
                Photo.moderation_status == ModerationStatus.PENDING,
                Photo.next_check_at.is_(None),
            )
            .values(moderation_status=ModerationStatus.REJECTED, moderation_reason=reason, files_due=True)
            .returning(Photo.id)
        )
        await self.db.commit()
        return updated.scalar_one_or_none() is not None

    async def get_visible_for_update(self, photo_id: uuid.UUID) -> Photo | None:
        """A Photo anyone may see (as in ``gallery_of``), locked until the transaction ends; else None."""
        stmt = (
            select(Photo)
            .join(Review, Review.id == Photo.review_id)
            .where(
                Photo.id == photo_id,
                Photo.moderation_status == ModerationStatus.APPROVED,
                Review.moderation_status == ModerationStatus.APPROVED,
                Photo.files_at == PhotoFiles.PUBLIC,
            )
            .with_for_update(of=Photo)
            .execution_options(populate_existing=True)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def lock_not_rejected_on_review(self, review_id: uuid.UUID) -> list[Photo]:
        """A Review's Photos that aren't Rejected yet, locked until the transaction ends."""
        stmt = (
            select(Photo)
            .where(Photo.review_id == review_id, Photo.moderation_status != ModerationStatus.REJECTED)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def mark_review_files_due(self, review_id: uuid.UUID) -> None:
        """Note (in the current transaction) that a Review's Photos' files may need to move: its status changed."""
        await self.db.execute(
            # Every Photo not yet Rejected, even one still being processed: the UPDATE waits on its row
            # lock, so a Photo committed just after this decision is marked again rather than missed.
            update(Photo)
            .where(Photo.review_id == review_id, Photo.moderation_status != ModerationStatus.REJECTED)
            .values(files_due=True)
        )

    async def approve_kept_with_review(self, review_id: uuid.UUID, rejected_with_review: str) -> None:
        """Approve (in the current transaction) the Photos Rejected with their Review whose files were kept."""
        await self.db.execute(
            update(Photo)
            .where(
                Photo.review_id == review_id,
                Photo.moderation_status == ModerationStatus.REJECTED,
                Photo.moderation_reason == rejected_with_review,
                Photo.rejected_by_check_at.is_not(None),
                Photo.files_at != PhotoFiles.NONE,  # kept (a move to hidden/ may still be due)
            )
            .values(
                moderation_status=ModerationStatus.APPROVED,
                moderation_reason=None,
                rejected_by_check_at=None,
                files_due=True,
            )
            .execution_options(synchronize_session=False)
        )

    async def mark_expired_rejections_due(self, rejected_before: datetime) -> None:
        """Mark due, and commit, the files kept for Photos the check Rejected before ``rejected_before``."""
        await self.db.execute(
            update(Photo)
            .where(
                Photo.moderation_status == ModerationStatus.REJECTED,
                Photo.rejected_by_check_at < rejected_before,
                Photo.files_at != PhotoFiles.NONE,
            )
            .values(files_due=True)
        )
        await self.db.commit()

    async def files_due(
        self, limit: int, review_id: uuid.UUID | None = None, photo_id: uuid.UUID | None = None
    ) -> list[uuid.UUID]:
        """Photos whose files may be in the wrong place (optionally only one Review's, or one Photo)."""
        stmt = select(Photo.id).where(Photo.files_due.is_(True))
        if review_id is not None:
            stmt = stmt.where(Photo.review_id == review_id)
        if photo_id is not None:
            stmt = stmt.where(Photo.id == photo_id)
        # Random order: Photos whose moves keep failing can't starve the rest of a sweep.
        return list((await self.db.execute(stmt.order_by(func.random()).limit(limit))).scalars().all())

    async def lock_files_due(self, photo_id: uuid.UUID) -> tuple[Photo, ModerationStatus] | None:
        """A Photo still due for a files move, and its Review's status, locked (None if another worker has it)."""
        stmt = (
            select(Photo, Review.moderation_status)
            .join(Review, Review.id == Photo.review_id)
            .where(Photo.id == photo_id, Photo.files_due.is_(True))
            .with_for_update(of=Photo, skip_locked=True)
            .execution_options(populate_existing=True)
        )
        row = (await self.db.execute(stmt)).one_or_none()
        return (row[0], row[1]) if row else None

    async def files_moved(self, photo: Photo, files_at: PhotoFiles) -> None:
        """Record where a Photo's files now are, and commit."""
        photo.files_at = files_at
        photo.files_due = False
        await self.db.commit()

    async def get_for_update(self, photo_id: uuid.UUID) -> Photo | None:
        """A Photo, locked until the transaction ends (so concurrent decisions take turns)."""
        stmt = select(Photo).where(Photo.id == photo_id).with_for_update().execution_options(populate_existing=True)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def add_check_verdict(self, photo: Photo, stage: CheckStage, verdict: Verdict) -> None:
        """Keep a Check Verdict on a Photo for Moderators, in the caller's transaction."""
        self.db.add(CheckVerdict(photo_id=photo.id, stage=stage, outcome=verdict.outcome, reason=verdict.reason))
        await self.db.flush()

    async def check_verdicts_of(self, photo_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[CheckVerdict]]:
        """Each Photo's Check Verdicts, oldest first, in one query (none for no ids)."""
        if not photo_ids:
            return {}
        rows = await self.db.execute(
            select(CheckVerdict)
            .where(CheckVerdict.photo_id.in_(photo_ids))
            .order_by(CheckVerdict.created_at, CheckVerdict.id)
        )
        found: dict[uuid.UUID, list[CheckVerdict]] = {photo_id: [] for photo_id in photo_ids}
        for verdict in rows.scalars():
            found[verdict.photo_id].append(verdict)  # type: ignore[index]  # set: it was selected by photo_id
        return found

    async def needing_review(self, limit: int, offset: int) -> list[Photo]:
        """Photos held for a Moderator, oldest first."""
        stmt = (
            select(Photo)
            .where(Photo.moderation_status == ModerationStatus.NEEDS_REVIEW)
            .order_by(Photo.created_at, Photo.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def rejected_by_check_since(
        self, since: datetime, limit: int, offset: int, except_reason: str
    ) -> list[Photo]:
        """Photos the Automated Check Rejected since ``since`` (except those with ``except_reason``), oldest first.

        Only those whose Review isn't Rejected: they can't be shown until it is overturned.
        """
        stmt = (
            select(Photo)
            .join(Review, Review.id == Photo.review_id)
            .where(
                Review.moderation_status != ModerationStatus.REJECTED,
                Photo.moderation_status == ModerationStatus.REJECTED,
                Photo.rejected_by_check_at >= since,
                Photo.moderation_reason.is_distinct_from(except_reason),
            )
            .order_by(Photo.rejected_by_check_at, Photo.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def commit(self) -> None:
        """Commit the current transaction."""
        await self.db.commit()

    async def schedule_retry(self, photo: Photo, attempts: int, next_check_at: datetime) -> None:
        """Record a failed Automated Check and when to try again."""
        photo.check_attempts = attempts
        photo.next_check_at = next_check_at
        photo.checking_until = None
        await self.db.commit()

    async def mark_confirmed(self, photo_id: uuid.UUID, due_at: datetime) -> bool:
        """Record that a Photo's upload is confirmed and due for processing by ``due_at``.

        Conditional, so it can't race the hourly cleanup of unconfirmed uploads:
        False if the Photo is gone or was already confirmed.
        """
        updated = await self.db.execute(
            update(Photo)
            .where(Photo.id == photo_id, Photo.next_check_at.is_(None))
            .values(next_check_at=due_at)
            .returning(Photo.id)
        )
        await self.db.commit()
        return updated.scalar_one_or_none() is not None

    async def claim_for_check(self, photo_id: uuid.UUID, now: datetime, lease: timedelta) -> Photo | None:
        """Atomically take a Pending Photo for processing; None if it isn't Pending, isn't due, or is taken."""
        claimed = await self.db.execute(
            update(Photo)
            .where(
                Photo.id == photo_id,
                Photo.moderation_status == ModerationStatus.PENDING,
                or_(Photo.check_attempts == 0, Photo.next_check_at <= now),
                or_(Photo.checking_until.is_(None), Photo.checking_until <= now),
            )
            .values(checking_until=now + lease)
            .returning(Photo.id)
        )
        await self.db.commit()
        if claimed.scalar_one_or_none() is None:
            return None
        return await self.get_by_id(photo_id)

    async def get_pending_due(self, now: datetime, limit: int) -> list[uuid.UUID]:
        """Ids of Pending Photos whose check is due and not under way, soonest-due first."""
        rows = await self.db.execute(
            select(Photo.id)
            .where(
                Photo.moderation_status == ModerationStatus.PENDING,
                Photo.next_check_at <= now,
                or_(Photo.checking_until.is_(None), Photo.checking_until <= now),
            )
            .order_by(Photo.next_check_at)
            .limit(limit)
        )
        return list(rows.scalars())

    async def gallery_of(self, place_ids: list[uuid.UUID], limit: int) -> dict[uuid.UUID, list[Photo]]:
        """Each Place's ``limit`` newest visible Photos, in one query.

        Visible: Approved, on an Approved Review, with its files public.
        """
        newest_first = (
            func.row_number().over(partition_by=Photo.place_id, order_by=Photo.created_at.desc()).label("position")
        )
        ranked = (
            select(Photo.id, newest_first)
            .join(Review, Review.id == Photo.review_id)
            .where(
                Photo.place_id.in_(place_ids),
                Photo.moderation_status == ModerationStatus.APPROVED,
                Review.moderation_status == ModerationStatus.APPROVED,
                # Decisions commit before the files move: until they're public, their URLs don't load.
                Photo.files_at == PhotoFiles.PUBLIC,
            )
            .subquery()
        )
        rows = await self.db.execute(
            select(Photo)
            .join(ranked, ranked.c.id == Photo.id)
            .where(ranked.c.position <= limit)
            .order_by(Photo.created_at.desc())
        )
        galleries: dict[uuid.UUID, list[Photo]] = {place_id: [] for place_id in place_ids}
        for photo in rows.scalars():
            galleries[photo.place_id].append(photo)
        return galleries

    async def covers_of(self, place_ids: list[uuid.UUID]) -> dict[uuid.UUID, Photo]:
        """Each Place's cover, in one query.

        The visible Photo (as in ``gallery_of``) a Moderator chose; otherwise the visible Photo from the
        highest-voted Review, newest first on ties.
        """
        rows = await self.db.execute(
            select(Photo)
            .join(Review, Review.id == Photo.review_id)
            .join(Place, Place.id == Photo.place_id)
            .where(
                Photo.place_id.in_(place_ids),
                Photo.moderation_status == ModerationStatus.APPROVED,
                Review.moderation_status == ModerationStatus.APPROVED,
                Photo.files_at == PhotoFiles.PUBLIC,
            )
            .order_by(
                Photo.place_id,
                (Photo.id == Place.cover_photo_id).is_(True).desc(),
                (Review.upvote_count - Review.downvote_count).desc(),
                Photo.created_at.desc(),
            )
            .distinct(Photo.place_id)
        )
        return {photo.place_id: photo for photo in rows.scalars()}

    async def on_reviews(
        self, review_ids: list[uuid.UUID], viewer_id: uuid.UUID | None
    ) -> dict[uuid.UUID, list[Photo]]:
        """Each Review's Photos, oldest first, in one query.

        Visible ones (Approved, with files public) and the viewer's own in any status.
        """
        visible = and_(Photo.moderation_status == ModerationStatus.APPROVED, Photo.files_at == PhotoFiles.PUBLIC)
        if viewer_id is not None:
            visible = or_(visible, Photo.author_id == viewer_id)
        rows = await self.db.execute(
            select(Photo).where(Photo.review_id.in_(review_ids), visible).order_by(Photo.created_at)
        )
        found: dict[uuid.UUID, list[Photo]] = {review_id: [] for review_id in review_ids}
        for photo in rows.scalars():
            found[photo.review_id].append(photo)
        return found

    async def delete_upload_request(self, photo_id: uuid.UUID) -> bool:
        """Delete a requested Photo whose upload was never confirmed; False if it's gone or already confirmed.

        Conditional, like ``mark_confirmed``, so a cancel and a confirm can't both win.
        """
        deleted = await self.db.execute(
            delete(Photo)
            .where(
                Photo.id == photo_id,
                Photo.moderation_status == ModerationStatus.PENDING,
                Photo.next_check_at.is_(None),  # set when the upload is confirmed
            )
            .returning(Photo.id)
        )
        await self.db.commit()
        return deleted.scalar_one_or_none() is not None

    async def delete_unconfirmed(self, created_before: datetime) -> list[uuid.UUID]:
        """Delete Photos requested before ``created_before`` whose upload was never confirmed; return their ids."""
        deleted = await self.db.execute(
            delete(Photo)
            .where(
                Photo.moderation_status == ModerationStatus.PENDING,
                Photo.next_check_at.is_(None),  # set when the upload is confirmed
                Photo.created_at < created_before,
            )
            .returning(Photo.id)
        )
        await self.db.commit()
        return list(deleted.scalars())
