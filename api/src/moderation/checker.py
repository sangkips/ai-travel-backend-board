"""The Automated Check interface (see GLOSSARY.md and docs/adr/0002).

The rest of the app only knows this interface; providers live beside it and
are chosen by ``MODERATION_PROVIDER``.
"""

from dataclasses import dataclass, field
from typing import Protocol

from src.models.enums import ModerationStatus, ReportReason


@dataclass(frozen=True)
class Verdict:
    """An Automated Check's decision: APPROVED, REJECTED or NEEDS_REVIEW, with a reason when not approved.

    ``accuses_named_person``: the text accuses a named private individual of wrongdoing. Such text always goes to a
    Moderator (docs/adr/0006): it is never approved by the check, nor given a second opinion.
    """

    outcome: ModerationStatus
    reason: str | None = None
    accuses_named_person: bool = False
    # Which (provider, model) gave it, when known: a fallback may have stood in (docs/adr/0007). Not part of equality.
    judged_by: tuple[str, str] | None = field(default=None, compare=False)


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

    async def second_opinion(self, text: str, first: Verdict) -> Verdict:
        """Look again at ``text`` the first check couldn't decide (told why), for a firmer Verdict."""
        ...

    async def second_opinion_photo(self, photo: bytes, content_type: str, first: Verdict) -> Verdict:
        """Look again at a Photo the first check couldn't decide (told why), for a firmer Verdict."""
        ...

    async def after_reports(self, text: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Look again at a Review's ``text`` that Reports hid (told their reasons): Approve restores it.

        Return each look taken, in order (a second model looks if the first is unsure); the last decides.
        """
        ...

    async def after_reports_photo(self, photo: bytes, content_type: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Look again at a Photo that Reports hid (told their reasons), as ``after_reports`` does for text."""
        ...
