"""Which provider the Automated Check asks at each stage, through fake adapters (docs/adr/0007)."""

import json

from src.models.enums import ModerationStatus, ReportReason
from src.moderation.adapter import Filtered, Part
from src.moderation.checker import Verdict
from src.moderation.model_checker import Judge, ModelChecker


class FakeAdapter:
    def __init__(self, provider: str, *replies: str | Filtered | Exception) -> None:
        self.provider = provider
        self.replies = list(replies)
        self.calls: list[tuple[str, str, list[Part]]] = []
        self.delay = 0.0

    async def judge(self, model: str, rules: str, parts: list[Part], schema: dict) -> str | None | Filtered:
        self.calls.append((model, rules, parts))
        if self.delay:
            import asyncio

            await asyncio.sleep(self.delay)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def verdict(outcome: str, reason: str | None = None) -> str:
    return json.dumps({"verdict": outcome, "reason": reason, "accuses_named_person": False})


async def test_a_look_after_reports_is_asked_of_the_first_provider():
    first = FakeAdapter("gemini", verdict("APPROVED"))
    second = FakeAdapter("openai")
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    assert await checker.after_reports("Quiet beach", [ReportReason.SPAM]) == [Verdict(ModerationStatus.APPROVED)]

    assert [model for model, _, _ in first.calls] == ["gemini-fast"]
    assert second.calls == []


async def test_a_photos_look_after_reports_is_asked_of_the_first_provider():
    first = FakeAdapter("gemini", verdict("REJECTED", "Nudity"))
    second = FakeAdapter("openai")
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    looks = await checker.after_reports_photo(b"\xff\xd8", "image/jpeg", [ReportReason.EXPLICIT])

    assert looks == [Verdict(ModerationStatus.REJECTED, "Nudity")]
    assert [model for model, _, _ in first.calls] == ["gemini-fast"]
    assert second.calls == []


async def test_when_the_first_provider_is_unsure_after_reports_the_second_provider_looks_too():
    first = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Can't tell if it is an ad"))
    second = FakeAdapter("openai", verdict("REJECTED", "Advertising"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    result = await checker.after_reports("Best rates at Sunny Lodge, book now", [ReportReason.SPAM])

    assert result == [
        Verdict(ModerationStatus.NEEDS_REVIEW, "Can't tell if it is an ad"),
        Verdict(ModerationStatus.REJECTED, "Advertising"),
    ]
    [(model, rules, parts)] = second.calls
    assert model == "gpt-careful"
    sent = "\n".join(str(p) for p in parts)
    assert "Can't tell if it is an ad" in sent
    assert "spam" in sent
    assert "Best rates at Sunny Lodge" in sent
    assert "reported" in rules.lower()
    assert "second opinion" in rules.lower()


async def test_without_a_second_provider_an_unsure_look_after_reports_is_not_asked_twice():
    only = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Can't tell"))
    checker = ModelChecker(Judge(only, "gemini-fast"))

    result = await checker.after_reports("Odd place", [ReportReason.OTHER])

    assert result == [Verdict(ModerationStatus.NEEDS_REVIEW, "Can't tell")]
    assert len(only.calls) == 1


async def test_an_accusation_against_a_named_person_is_not_sent_to_the_second_provider_after_reports():
    accuses = json.dumps({"verdict": "NEEDS_REVIEW", "reason": "Names a guard", "accuses_named_person": True})
    first = FakeAdapter("gemini", accuses)
    second = FakeAdapter("openai", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    result = await checker.after_reports("Musa at the gate is a thief", [ReportReason.ABUSIVE])

    assert result == [Verdict(ModerationStatus.NEEDS_REVIEW, "Names a guard", accuses_named_person=True)]
    assert second.calls == []


async def test_when_the_first_provider_is_unsure_about_a_reported_photo_the_second_provider_looks_too():
    from src.moderation.adapter import Image
    from src.moderation.prompts import PHOTO_RULES

    first = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Too dark to tell"))
    second = FakeAdapter("openai", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    result = await checker.after_reports_photo(b"\xff\xd8", "image/jpeg", [ReportReason.EXPLICIT])

    assert result == [Verdict(ModerationStatus.NEEDS_REVIEW, "Too dark to tell"), Verdict(ModerationStatus.APPROVED)]
    [(model, rules, parts)] = second.calls
    assert model == "gpt-careful"
    assert Image(b"\xff\xd8", "image/jpeg") in parts
    sent = "\n".join(p for p in parts if isinstance(p, str))
    assert "Too dark to tell" in sent
    assert "explicit" in sent
    assert rules.startswith(PHOTO_RULES)
    assert "second opinion" in rules.lower()
    assert "reported" in rules.lower()


async def test_text_the_first_providers_filter_blocked_gets_a_real_second_opinion_from_the_second_provider():
    # Regression guard (mutation-verified): the reason for a second provider (docs/adr/0007).
    first = FakeAdapter("gemini", Filtered())
    second = FakeAdapter("openai", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    blocked = await checker.check("I was assaulted at the camp")
    result = await checker.second_opinion("I was assaulted at the camp", blocked)

    assert blocked.outcome is ModerationStatus.NEEDS_REVIEW
    assert result == Verdict(ModerationStatus.APPROVED)
    [(model, _, parts)] = second.calls
    assert model == "gpt-careful"
    assert "safety filter" in str(parts)


async def test_when_the_second_provider_is_down_after_reports_the_first_providers_look_still_counts(caplog):
    from src.moderation.checker import CheckUnavailableError

    first = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Can't tell if it is an ad"))
    second = FakeAdapter("openai", CheckUnavailableError("OpenAI-compatible request to gpt-careful failed: 429"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"))

    result = await checker.after_reports("Best rates at Sunny Lodge", [ReportReason.SPAM])

    assert result == [Verdict(ModerationStatus.NEEDS_REVIEW, "Can't tell if it is an ad")]
    assert "gpt-careful" in caplog.text  # the operator sees which model failed


def down(model: str) -> Exception:
    from src.moderation.checker import CheckUnavailableError

    return CheckUnavailableError(f"request to {model} failed: 503")


async def test_when_the_first_provider_is_down_the_first_check_falls_back_in_order():
    first = FakeAdapter("gemini", down("gemini-fast"))
    groq = FakeAdapter("openai:https://api.groq.com/openai/v1/", down("llama"))
    cohere = FakeAdapter("cohere", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), fallbacks=[Judge(groq, "llama"), Judge(cohere, "command-a")])

    assert await checker.check("Lovely camp") == Verdict(ModerationStatus.APPROVED)
    assert [len(first.calls), len(groq.calls), len(cohere.calls)] == [1, 1, 1]


async def test_a_second_opinion_and_a_look_after_reports_fall_back_too():
    # Regression guard (mutation-verified): every stage, not just the first check.
    first = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Unsure"))
    second = FakeAdapter("openai", down("gpt-careful"), down("gpt-careful"))
    cohere = FakeAdapter("cohere", verdict("APPROVED"), verdict("REJECTED", "Advertising"))
    checker = ModelChecker(Judge(first, "gemini-fast"), Judge(second, "gpt-careful"), [Judge(cohere, "command-a")])

    assert await checker.second_opinion("Odd place", Verdict(ModerationStatus.NEEDS_REVIEW, "Unsure")) == Verdict(
        ModerationStatus.APPROVED
    )
    looks = await checker.after_reports("Best rates", [ReportReason.SPAM])

    assert looks == [
        Verdict(ModerationStatus.NEEDS_REVIEW, "Unsure"),
        Verdict(ModerationStatus.REJECTED, "Advertising"),
    ]


async def test_an_unsure_verdict_does_not_fall_back():
    # Regression guard (mutation-verified): fallbacks are for outages; doubt is the second provider's job.
    first = FakeAdapter("gemini", verdict("NEEDS_REVIEW", "Unsure"))
    cohere = FakeAdapter("cohere", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), fallbacks=[Judge(cohere, "command-a")])

    assert await checker.check("Odd place") == Verdict(ModerationStatus.NEEDS_REVIEW, "Unsure")
    assert cohere.calls == []


async def test_when_every_provider_is_down_the_check_is_tried_again_later():
    # Regression guard (mutation-verified): the last fallback's outage is the check's.
    import pytest

    from src.moderation.checker import CheckUnavailableError

    first = FakeAdapter("gemini", down("gemini-fast"))
    cohere = FakeAdapter("cohere", down("command-a"))
    checker = ModelChecker(Judge(first, "gemini-fast"), fallbacks=[Judge(cohere, "command-a")])

    with pytest.raises(CheckUnavailableError, match="command-a"):
        await checker.check("Odd place")


async def test_a_stage_that_runs_out_of_time_stops_falling_back_and_is_tried_again_later():
    # Each stage's tries, fallbacks included, must fit the check's lease (ModerationService.CHECK_LEASE).
    import pytest

    from src.moderation.checker import CheckUnavailableError

    first = FakeAdapter("gemini", down("gemini-fast"))
    first.delay = 0.2  # e.g. a request that ran to its timeout
    cohere = FakeAdapter("cohere", verdict("APPROVED"))
    checker = ModelChecker(Judge(first, "gemini-fast"), fallbacks=[Judge(cohere, "command-a")], stage_seconds=0.1)

    with pytest.raises(CheckUnavailableError, match="time"):
        await checker.check("Odd place")
    assert cohere.calls == []


async def test_a_filter_block_by_a_fallback_still_gets_a_second_opinion_from_the_model_that_never_saw_it():
    gemini = FakeAdapter("gemini", down("gemini-fast"), verdict("APPROVED"))
    cohere = FakeAdapter("cohere", Filtered())
    checker = ModelChecker(Judge(gemini, "gemini-fast"), fallbacks=[Judge(cohere, "command-a")])

    blocked = await checker.check("I was assaulted at the camp")
    result = await checker.second_opinion("I was assaulted at the camp", blocked)

    assert blocked.outcome is ModerationStatus.NEEDS_REVIEW
    assert result == Verdict(ModerationStatus.APPROVED)
    assert len(gemini.calls) == 2
