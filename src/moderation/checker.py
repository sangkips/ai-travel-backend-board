"""The Automated Check interface (see GLOSSARY.md and docs/adr/0002).

The rest of the app only knows this interface; providers live beside it and
are chosen by ``MODERATION_PROVIDER``.
"""

from dataclasses import dataclass
from typing import Protocol

from src.models.enums import ModerationStatus


@dataclass(frozen=True)
class Verdict:
    """An Automated Check's decision: APPROVED, REJECTED or NEEDS_REVIEW, with a reason when not approved."""

    outcome: ModerationStatus
    reason: str | None = None


class CheckUnavailableError(Exception):
    """The check couldn't run (outage, rate limit, unusable reply); try again later."""


class ContentChecker(Protocol):
    """Screens user-written text and Photos before they can be published."""

    async def check(self, text: str) -> Verdict:
        """Return a Verdict for ``text``, or raise CheckUnavailableError."""
        ...

    async def check_photo(self, photo: bytes, content_type: str) -> Verdict:
        """Return a Verdict for a Photo, or raise CheckUnavailableError."""
        ...
