"""The Automated Check, asked of a model through a provider's adapter (docs/adr/0007)."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace

from src.models.enums import ModerationStatus, ReportReason
from src.moderation.adapter import Filtered, Image, ModelAdapter, Part
from src.moderation.checker import CheckUnavailableError, Verdict
from src.moderation.prompts import (
    AFTER_REPORTS,
    PHOTO_AFTER_REPORTS,
    PHOTO_RESPONSE_SCHEMA,
    PHOTO_RULES,
    PHOTO_SECOND_OPINION,
    PHOTO_SECOND_OPINION_AFTER_REPORTS,
    PROVIDER_FILTERED,
    RESPONSE_SCHEMA,
    RULES,
    SECOND_OPINION,
    SECOND_OPINION_AFTER_REPORTS,
    escape,
    first_check,
    parse,
    reports,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Judge:
    """A model, and the adapter for the provider that serves it."""

    adapter: ModelAdapter
    model: str


class ModelChecker:
    """Screens review text (``RULES``) and Photos (``PHOTO_RULES``) with a model; ``second`` looks when it is unsure."""

    def __init__(
        self,
        first: Judge,
        second: Judge | None = None,
        fallbacks: Sequence[Judge] = (),
        stage_seconds: float = 120,
    ) -> None:
        """``stage_seconds``: the most one stage (a check, a second opinion, a look) may take, fallbacks included.

        A check claims its item for ModerationService.CHECK_LEASE and may take two stages: both must fit.
        """
        self._first = first
        self._second = second or first
        self._fallbacks = tuple(fallbacks)  # asked in order when a model can't be had, at every stage
        self._stage_seconds = stage_seconds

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

    async def after_reports(self, text: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Look again at review ``text`` that Reports hid, told their reasons: a fresh judgement, by the first model.

        If it is unsure, the second-opinion model looks too, told why (unless it is the same model, or the text
        accuses a named private person: a Moderator decides). Returns each look taken; the last decides.
        """
        look = await self._ask(self._first, RULES + AFTER_REPORTS, [f"{reports(reasons)}\n{_review(text)}"])
        if not self._worth_a_second_look(look):
            return [look]
        contents = f"{first_check(look)}\n{reports(reasons)}\n{_review(text)}"
        return await self._second_look_after_reports(look, RULES + SECOND_OPINION_AFTER_REPORTS, [contents])

    async def after_reports_photo(self, photo: bytes, content_type: str, reasons: list[ReportReason]) -> list[Verdict]:
        """Look again at a Photo that Reports hid, as ``after_reports`` does for text."""
        image = Image(photo, content_type)
        look = await self._ask(
            self._first, PHOTO_RULES + PHOTO_AFTER_REPORTS, [reports(reasons), image], PHOTO_RESPONSE_SCHEMA
        )
        if not self._worth_a_second_look(look):
            return [look]
        parts: list[Part] = [f"{first_check(look)}\n{reports(reasons)}", image]
        rules = PHOTO_RULES + PHOTO_SECOND_OPINION_AFTER_REPORTS
        return await self._second_look_after_reports(look, rules, parts, PHOTO_RESPONSE_SCHEMA)

    def _blocked_again(self, first: Verdict) -> bool:
        """Whether a second opinion would only hit the provider's filter again (the same model blocked the first)."""
        return first.reason == PROVIDER_FILTERED and self._asked_again(first)

    async def _second_look_after_reports(
        self, look: Verdict, rules: str, parts: list[Part], schema: dict = RESPONSE_SCHEMA
    ) -> list[Verdict]:
        """The first look, then the second model's; the first's alone if the second can't be had (it still counts)."""
        try:
            return [look, await self._ask(self._second, rules, parts, schema)]
        except CheckUnavailableError as exc:
            logger.warning("Second look after Reports unavailable; the first look stands: %s", exc)
            return [look]

    def _worth_a_second_look(self, look: Verdict) -> bool:
        """Whether a look after Reports goes to the second model too: only if the first was unsure (docs/adr/0007).

        An accusation against a named private person goes to a Moderator as it is (docs/adr/0006).
        """
        unsure = look.outcome is ModerationStatus.NEEDS_REVIEW and not look.accuses_named_person
        return unsure and not self._asked_again(look)

    def _asked_again(self, verdict: Verdict) -> bool:
        """Whether a second look would go to the very model that gave ``verdict`` (by name, whatever the client).

        Usually the first model; a fallback if the first couldn't be had.
        """
        return (verdict.judged_by or _identity(self._first)) == _identity(self._second)

    async def _ask(self, judge: Judge, rules: str, parts: list[Part], schema: dict = RESPONSE_SCHEMA) -> Verdict:
        """``judge``'s Verdict, or, if it can't be had, the first fallback's that can; else CheckUnavailableError."""
        try:
            async with asyncio.timeout(self._stage_seconds):
                return await self._ask_in_turn(judge, rules, parts, schema)
        except TimeoutError as exc:
            raise CheckUnavailableError(f"{judge.model} and its fallbacks ran out of time") from exc

    async def _ask_in_turn(self, judge: Judge, rules: str, parts: list[Part], schema: dict) -> Verdict:
        for fallback in self._fallbacks:
            try:
                return await self._ask_one(judge, rules, parts, schema)
            except CheckUnavailableError as exc:
                logger.warning("Automated Check falling back to %s: %s", fallback.model, exc)
                judge = fallback
        return await self._ask_one(judge, rules, parts, schema)

    async def _ask_one(self, judge: Judge, rules: str, parts: list[Part], schema: dict) -> Verdict:
        reply = await judge.adapter.judge(judge.model, rules, parts, schema)
        # An honest account of a crime can trip a provider filter: a person decides, not the filter.
        if isinstance(reply, Filtered):
            return Verdict(ModerationStatus.NEEDS_REVIEW, PROVIDER_FILTERED, judged_by=_identity(judge))
        try:
            return replace(parse(reply), judged_by=_identity(judge))
        except CheckUnavailableError as exc:
            raise CheckUnavailableError(f"{judge.model}: {exc}") from exc


def _identity(judge: Judge) -> tuple[str, str]:
    """A model as its safety filter sees it: the same provider (and server) and model share one."""
    return (judge.adapter.provider, judge.model)


def _review(text: str) -> str:
    return f"<review>\n{escape(text)}\n</review>"
