"""A checker that approves everything; settings refuse it outside dev and test."""

from src.models.enums import ModerationStatus
from src.moderation.checker import Verdict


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
