"""A checker that approves everything; settings refuse it outside dev and test."""

from src.models.enums import ModerationStatus, ReportReason
from src.moderation.checker import Verdict

NO_LOOK_AFTER_REPORTS = "No AI provider to look after Reports: a Moderator decides"


class ApproveEverything:
    """Approves all text, so local development works without an AI provider."""

    async def check(self, text: str) -> Verdict:
        """Approve ``text`` unconditionally."""
        return Verdict(ModerationStatus.APPROVED)

    async def check_photo(self, photo: bytes, content_type: str) -> Verdict:
        """Approve a Photo unconditionally."""
        return Verdict(ModerationStatus.APPROVED)

    async def second_opinion(self, text: str, first: Verdict) -> Verdict:
        """Approve ``text`` unconditionally."""
        return Verdict(ModerationStatus.APPROVED)

    async def second_opinion_photo(self, photo: bytes, content_type: str, first: Verdict) -> Verdict:
        """Approve a Photo unconditionally."""
        return Verdict(ModerationStatus.APPROVED)

    async def after_reports(self, text: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Leave Reported text for a Moderator: approving everything would undo every Report."""
        return [Verdict(ModerationStatus.NEEDS_REVIEW, NO_LOOK_AFTER_REPORTS)]

    async def after_reports_photo(self, photo: bytes, content_type: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Leave a Reported Photo for a Moderator."""
        return [Verdict(ModerationStatus.NEEDS_REVIEW, NO_LOOK_AFTER_REPORTS)]
