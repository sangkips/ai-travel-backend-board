"""Review repository – all DB access for the reviews table."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.check_verdicts import CheckVerdict
from src.models.enums import CheckStage, ModerationStatus
from src.models.reviews import Review
from src.moderation.checker import Verdict


class ReviewRepository:
    """Data-access layer for Review records."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, review: Review) -> Review:
        """Persist a new review and return it with DB-generated fields."""
        self.db.add(review)
        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def get_for_update(self, review_id: uuid.UUID) -> Review | None:
        """Return a review, locking its row until the transaction ends (so concurrent changes take turns)."""
        result = await self.db.execute(
            select(Review).where(Review.id == review_id).with_for_update().execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def get_by_id(self, review_id: uuid.UUID) -> Review | None:
        """Return a review by primary key, or None."""
        result = await self.db.execute(select(Review).where(Review.id == review_id))
        return result.scalar_one_or_none()

    async def refresh(self, review: Review) -> Review:
        """Reload a review's columns from the database (e.g. after the worker changed it)."""
        await self.db.refresh(review)
        return review

    async def get_by_place(
        self,
        place_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
        viewer_id: uuid.UUID | None = None,
    ) -> list[Review]:
        """Return a place's Approved reviews, plus the viewer's own in any status, newest first."""
        visible = Review.moderation_status == ModerationStatus.APPROVED
        if viewer_id is not None:
            visible = or_(visible, Review.author_id == viewer_id)
        result = await self.db.execute(
            select(Review)
            .where(Review.place_id == place_id, visible)
            .order_by(Review.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def add_check_verdict(self, review: Review, stage: CheckStage, verdict: Verdict) -> None:
        """Keep a Check Verdict on a Review for Moderators, in the caller's transaction."""
        self.db.add(CheckVerdict(review_id=review.id, stage=stage, outcome=verdict.outcome, reason=verdict.reason))
        await self.db.flush()

    async def check_verdicts_of(self, review_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[CheckVerdict]]:
        """Each Review's Check Verdicts, oldest first, in one query (none for no ids)."""
        if not review_ids:
            return {}
        rows = await self.db.execute(
            select(CheckVerdict)
            .where(CheckVerdict.review_id.in_(review_ids))
            .order_by(CheckVerdict.created_at, CheckVerdict.id)
        )
        found: dict[uuid.UUID, list[CheckVerdict]] = {review_id: [] for review_id in review_ids}
        for verdict in rows.scalars():
            found[verdict.review_id].append(verdict)  # type: ignore[index]  # set: it was selected by review_id
        return found

    async def needing_review(self, limit: int, offset: int) -> list[Review]:
        """Reviews held for a Moderator, oldest first."""
        stmt = (
            select(Review)
            .where(Review.moderation_status == ModerationStatus.NEEDS_REVIEW)
            .order_by(Review.created_at, Review.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def rejected_by_check_since(self, since: datetime, limit: int, offset: int) -> list[Review]:
        """Reviews the Automated Check Rejected since ``since``, oldest first."""
        stmt = (
            select(Review)
            .where(Review.moderation_status == ModerationStatus.REJECTED, Review.rejected_by_check_at >= since)
            .order_by(Review.rejected_by_check_at, Review.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_by_author(
        self,
        author_id: uuid.UUID,
        limit: int = 20,
        approved_only: bool = False,
    ) -> list[Review]:
        """Return reviews written by a specific user, newest first (optionally only Approved ones)."""
        stmt = select(Review).where(Review.author_id == author_id)
        if approved_only:
            stmt = stmt.where(Review.moderation_status == ModerationStatus.APPROVED)
        result = await self.db.execute(stmt.order_by(Review.created_at.desc()).limit(limit))
        return list(result.scalars().all())

    async def claim_for_check(self, review_id: uuid.UUID, now: datetime, lease: timedelta) -> Review | None:
        """Atomically take a Pending review for checking; None if it isn't Pending, isn't due for a retry, or is taken.

        The lease stops a second worker (or a re-queued job) checking the same
        review at once; it lapses on its own if the worker dies mid-check.
        """
        claimed = await self.db.execute(
            update(Review)
            .where(
                Review.id == review_id,
                Review.moderation_status == ModerationStatus.PENDING,
                # The first check runs at once; retries wait for their time,
                # so queued duplicates can't skip the backoff.
                or_(Review.check_attempts == 0, Review.next_check_at <= now),
                or_(Review.checking_until.is_(None), Review.checking_until <= now),
            )
            .values(checking_until=now + lease)
            .returning(Review.id)
        )
        await self.db.commit()
        if claimed.scalar_one_or_none() is None:
            return None
        return await self.get_by_id(review_id)

    async def set_moderation(
        self,
        review: Review,
        status: ModerationStatus,
        reason: str | None,
        commit: bool = True,
        by_check_at: datetime | None = None,
    ) -> None:
        """Record a review's Moderation Status and the reason shown to its author.

        ``by_check_at``: when the Automated Check Rejected it (a Moderator may overturn that); any other
        decision clears it. Pass ``commit=False`` to make it part of a larger transaction.
        """
        review.moderation_status = status
        review.moderation_reason = reason
        review.rejected_by_check_at = by_check_at if status is ModerationStatus.REJECTED else None
        review.next_check_at = None
        review.checking_until = None
        if commit:
            await self.db.commit()
        else:
            await self.db.flush()

    async def schedule_retry(self, review: Review, attempts: int, next_check_at: datetime) -> None:
        """Record a failed Automated Check, release the check lease, and set when to try again."""
        review.check_attempts = attempts
        review.next_check_at = next_check_at
        review.checking_until = None
        await self.db.commit()

    async def commit(self) -> None:
        """Commit the current transaction."""
        await self.db.commit()

    async def rollback(self) -> None:
        """Abandon the current transaction's uncommitted changes."""
        await self.db.rollback()

    async def get_pending_due(self, now: datetime, limit: int) -> list[uuid.UUID]:
        """Return ids of Pending reviews whose check is due and not under way, soonest-due first.

        New reviews get a short grace period before they count as due, so the
        sweeper only picks up checks whose job was lost or failed.
        """
        result = await self.db.execute(
            select(Review.id)
            .where(
                Review.moderation_status == ModerationStatus.PENDING,
                Review.next_check_at <= now,
                or_(Review.checking_until.is_(None), Review.checking_until <= now),
            )
            .order_by(Review.next_check_at)
            .limit(limit)
        )
        return list(result.scalars().all())
