"""Photo repository – all DB access for the photos table."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import ModerationStatus
from src.models.photos import Photo
from src.models.reviews import Review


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
        self, photo: Photo, status: ModerationStatus, reason: str | None, commit: bool = True
    ) -> None:
        """Record a Photo's Moderation Status and the reason shown to its author."""
        photo.moderation_status = status
        photo.moderation_reason = reason
        photo.next_check_at = None
        photo.checking_until = None
        if commit:
            await self.db.commit()
        else:
            await self.db.flush()

    async def get_visible_for_update(self, photo_id: uuid.UUID) -> Photo | None:
        """A Photo anyone may see (it and its Review Approved), locked until the transaction ends; else None."""
        stmt = (
            select(Photo)
            .join(Review, Review.id == Photo.review_id)
            .where(
                Photo.id == photo_id,
                Photo.moderation_status == ModerationStatus.APPROVED,
                Review.moderation_status == ModerationStatus.APPROVED,
            )
            .with_for_update(of=Photo)
            .execution_options(populate_existing=True)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_for_update(self, photo_id: uuid.UUID) -> Photo | None:
        """A Photo, locked until the transaction ends (so concurrent decisions take turns)."""
        stmt = select(Photo).where(Photo.id == photo_id).with_for_update().execution_options(populate_existing=True)
        return (await self.db.execute(stmt)).scalar_one_or_none()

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
        """Each Place's ``limit`` newest visible Photos (Approved, on an Approved Review), in one query."""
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
        """Each Place's cover: its visible Photo from the highest-voted Review, newest first on ties; one query."""
        rows = await self.db.execute(
            select(Photo)
            .join(Review, Review.id == Photo.review_id)
            .where(
                Photo.place_id.in_(place_ids),
                Photo.moderation_status == ModerationStatus.APPROVED,
                Review.moderation_status == ModerationStatus.APPROVED,
            )
            .order_by(
                Photo.place_id,
                (Review.upvote_count - Review.downvote_count).desc(),
                Photo.created_at.desc(),
            )
            .distinct(Photo.place_id)
        )
        return {photo.place_id: photo for photo in rows.scalars()}

    async def on_reviews(
        self, review_ids: list[uuid.UUID], viewer_id: uuid.UUID | None
    ) -> dict[uuid.UUID, list[Photo]]:
        """Each Review's Photos, oldest first, in one query: Approved ones, plus the viewer's own in any status."""
        visible = Photo.moderation_status == ModerationStatus.APPROVED
        if viewer_id is not None:
            visible = or_(visible, Photo.author_id == viewer_id)
        rows = await self.db.execute(
            select(Photo).where(Photo.review_id.in_(review_ids), visible).order_by(Photo.created_at)
        )
        found: dict[uuid.UUID, list[Photo]] = {review_id: [] for review_id in review_ids}
        for photo in rows.scalars():
            found[photo.review_id].append(photo)
        return found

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
