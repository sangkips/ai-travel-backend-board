"""The Automated Check, asked of a model through a provider's adapter (docs/adr/0007)."""

from dataclasses import dataclass

from src.models.enums import ModerationStatus, ReportReason
from src.moderation.adapter import Filtered, Image, ModelAdapter, Part
from src.moderation.checker import CheckUnavailableError, Verdict
from src.moderation.prompts import (
    AFTER_REPORTS,
    PHOTO_AFTER_REPORTS,
    PHOTO_RESPONSE_SCHEMA,
    PHOTO_RULES,
    PHOTO_SECOND_OPINION,
    PROVIDER_FILTERED,
    RESPONSE_SCHEMA,
    RULES,
    SECOND_OPINION,
    escape,
    first_check,
    parse,
    reports,
)


@dataclass(frozen=True)
class Judge:
    """A model, and the adapter for the provider that serves it."""

    adapter: ModelAdapter
    model: str


class ModelChecker:
    """Screens review text (``RULES``) and Photos (``PHOTO_RULES``) with a model; ``second`` gives second opinions."""

    def __init__(self, first: Judge, second: Judge | None = None) -> None:
        self._first = first
        self._second = second or first

    async def check(self, text: str) -> Verdict:
        """Return the model's Verdict on review ``text``; raise CheckUnavailableError if it can't be had."""
        return await self._ask(self._first, RULES, [_review(text)])

    async def check_photo(self, photo: bytes, content_type: str) -> Verdict:
        """Return the model's Verdict on a Photo; raise CheckUnavailableError if it can't be had."""
        return await self._ask(self._first, PHOTO_RULES, [Image(photo, content_type)], PHOTO_RESPONSE_SCHEMA)

    async def second_opinion(self, text: str, first: Verdict) -> Verdict:
        """Look again at review ``text`` the first check couldn't decide, with the second-opinion model.

        Text the provider's filter blocked goes to a Moderator as it is if the same model would look again: the
        same filter would block it again.
        """
        if self._blocked_again(first):
            return first
        return await self._ask(self._second, RULES + SECOND_OPINION, [f"{first_check(first)}\n{_review(text)}"])

    async def second_opinion_photo(self, photo: bytes, content_type: str, first: Verdict) -> Verdict:
        """Look again at a Photo the first check couldn't decide, as ``second_opinion`` does for text."""
        if self._blocked_again(first):
            return first
        parts: list[Part] = [first_check(first), Image(photo, content_type)]
        return await self._ask(self._second, PHOTO_RULES + PHOTO_SECOND_OPINION, parts, PHOTO_RESPONSE_SCHEMA)

    async def after_reports(self, text: str, reasons: list[ReportReason]) -> Verdict:
        """Look again at review ``text`` that Reports hid, told their reasons, with the second-opinion model."""
        return await self._ask(self._second, RULES + AFTER_REPORTS, [f"{reports(reasons)}\n{_review(text)}"])

    async def after_reports_photo(self, photo: bytes, content_type: str, reasons: list[ReportReason]) -> Verdict:
        """Look again at a Photo that Reports hid, as ``after_reports`` does for text."""
        parts: list[Part] = [reports(reasons), Image(photo, content_type)]
        return await self._ask(self._second, PHOTO_RULES + PHOTO_AFTER_REPORTS, parts, PHOTO_RESPONSE_SCHEMA)

    def _blocked_again(self, first: Verdict) -> bool:
        """Whether a second opinion would only hit the provider's filter again (the same model blocked the first)."""
        same = (self._second.adapter.provider, self._second.model) == (self._first.adapter.provider, self._first.model)
        return first.reason == PROVIDER_FILTERED and same

    async def _ask(self, judge: Judge, rules: str, parts: list[Part], schema: dict = RESPONSE_SCHEMA) -> Verdict:
        reply = await judge.adapter.judge(judge.model, rules, parts, schema)
        # An honest account of a crime can trip a provider filter: a person decides, not the filter.
        if isinstance(reply, Filtered):
            return Verdict(ModerationStatus.NEEDS_REVIEW, PROVIDER_FILTERED)
        try:
            return parse(reply)
        except CheckUnavailableError as exc:
            raise CheckUnavailableError(f"{judge.model}: {exc}") from exc


def _review(text: str) -> str:
    return f"<review>\n{escape(text)}\n</review>"
