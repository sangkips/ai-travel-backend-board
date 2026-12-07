"""Report repository – all DB access for the reports table."""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import ReportReason
from src.models.reports import Report


class ReportRepository:
    """Data-access layer for Reports."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def add(self, reporter_id: uuid.UUID, review_id: uuid.UUID, reason: ReportReason) -> bool:
        """Record a Report in the current transaction; False if this user already reported it."""
        stmt = (
            insert(Report)
            .values(id=uuid.uuid4(), reporter_id=reporter_id, review_id=review_id, reason=reason)
            .on_conflict_do_nothing(constraint="uq_report_reporter_review")
            .returning(Report.id)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def count_open_on_review(self, review_id: uuid.UUID) -> int:
        """How many Reports of a Review no Moderator has settled yet."""
        stmt = select(func.count()).where(Report.review_id == review_id, Report.resolved_at.is_(None))
        return (await self.db.execute(stmt)).scalar_one()

    async def resolve_for_review(self, review_id: uuid.UUID, now: datetime) -> None:
        """Settle a Review's open Reports (in the current transaction): a Moderator has decided."""
        await self.db.execute(
            update(Report).where(Report.review_id == review_id, Report.resolved_at.is_(None)).values(resolved_at=now)
        )

    async def reasons_for_reviews(self, review_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[ReportReason]]:
        """Each Review's open Report reasons (who reported stays private), in one query."""
        rows = await self.db.execute(
            select(Report.review_id, Report.reason)
            .where(Report.review_id.in_(review_ids), Report.resolved_at.is_(None))
            .order_by(Report.created_at)
        )
        found: dict[uuid.UUID, list[ReportReason]] = {}
        for review_id, reason in rows:
            if review_id is not None:  # always, given the IN filter; narrows the type
                found.setdefault(review_id, []).append(reason)
        return found

    async def add_for_photo(self, reporter_id: uuid.UUID, photo_id: uuid.UUID, reason: ReportReason) -> bool:
        """Record a Report of a Photo in the current transaction; False if this user already reported it."""
        stmt = (
            insert(Report)
            .values(id=uuid.uuid4(), reporter_id=reporter_id, photo_id=photo_id, reason=reason)
            .on_conflict_do_nothing(constraint="uq_report_reporter_photo")
            .returning(Report.id)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def count_open_on_photo(self, photo_id: uuid.UUID) -> int:
        """How many Reports of a Photo no Moderator has settled yet."""
        stmt = select(func.count()).where(Report.photo_id == photo_id, Report.resolved_at.is_(None))
        return (await self.db.execute(stmt)).scalar_one()

    async def reasons_for_photos(self, photo_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[ReportReason]]:
        """Each Photo's open Report reasons (who reported stays private), in one query."""
        rows = await self.db.execute(
            select(Report.photo_id, Report.reason)
            .where(Report.photo_id.in_(photo_ids), Report.resolved_at.is_(None))
            .order_by(Report.created_at)
        )
        found: dict[uuid.UUID, list[ReportReason]] = {}
        for photo_id, reason in rows:
            if photo_id is not None:  # always, given the IN filter; narrows the type
                found.setdefault(photo_id, []).append(reason)
        return found

    async def resolve_for_photo(self, photo_id: uuid.UUID, now: datetime) -> None:
        """Settle a Photo's open Reports (in the current transaction): a Moderator has decided."""
        await self.db.execute(
            update(Report).where(Report.photo_id == photo_id, Report.resolved_at.is_(None)).values(resolved_at=now)
        )

    async def open_on_review(self, review_id: uuid.UUID) -> list[tuple[uuid.UUID, ReportReason]]:
        """A Review's open Reports, oldest first, as (id, reason)."""
        rows = await self.db.execute(
            select(Report.id, Report.reason)
            .where(Report.review_id == review_id, Report.resolved_at.is_(None))
            .order_by(Report.created_at, Report.id)
        )
        return [(report_id, reason) for report_id, reason in rows]

    async def open_on_photo(self, photo_id: uuid.UUID) -> list[tuple[uuid.UUID, ReportReason]]:
        """A Photo's open Reports, oldest first, as (id, reason)."""
        rows = await self.db.execute(
            select(Report.id, Report.reason)
            .where(Report.photo_id == photo_id, Report.resolved_at.is_(None))
            .order_by(Report.created_at, Report.id)
        )
        return [(report_id, reason) for report_id, reason in rows]
