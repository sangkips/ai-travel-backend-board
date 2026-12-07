"""The second opinion: what the first check can't decide gets a closer look before a Moderator (docs/adr/0006)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, sign_up


async def posted_review(client: httpx.AsyncClient, text: str) -> tuple[str, str, str]:
    """Post a Review with text (checked as it is posted); returns (review id, place id, author token)."""
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 2, tourismType: NATURE,'
        f' text: "{text}"}}) {{ id }} }}',
        token=author,
    )
    return d["createReview"]["id"], place_id, author


async def public_review_ids(client: httpx.AsyncClient, place_id: str) -> list[str]:
    d = await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ id }} }}')
    return [r["id"] for r in d["placeReviews"]]


async def test_a_review_the_first_check_could_not_decide_is_published_when_the_second_opinion_approves(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.needs_review("Unsure about the word 'robbed'")
    checker.second_opinion_approves()

    review_id, place_id, _ = await posted_review(client, "We were nearly robbed at the gate, take care")

    assert await public_review_ids(client, place_id) == [review_id]


async def test_a_review_the_second_opinion_rejects_is_rejected_and_its_author_told_why(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    # Regression guard (mutation-verified): the first green applied the second opinion's verdict.
    checker.needs_review("Might be a phone number")
    checker.second_opinion_rejects("Contains a phone number")

    review_id, place_id, author = await posted_review(client, "Call Musa on 0712 345 678 for rides")

    assert await public_review_ids(client, place_id) == []
    d = await data(client, "{ notifications { reviewId kind reason } }", token=author)
    assert {"reviewId": review_id, "kind": "REVIEW_REJECTED", "reason": "Contains a phone number"} in d["notifications"]


async def test_the_second_opinion_is_told_why_the_first_check_could_not_decide(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    # Regression guard (mutation-verified): the first green passed the first verdict along.
    checker.needs_review("Unsure about the word 'robbed'")
    checker.second_opinion_approves()

    await posted_review(client, "We were nearly robbed at the gate")

    assert checker.second_opinions_given == ["Unsure about the word 'robbed'"]


async def test_a_second_opinion_that_cannot_be_had_is_retried_and_its_verdicts_kept_once(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    # Regression guard (mutation-verified): a failed second opinion rolls the whole decision back.
    from datetime import datetime, timedelta

    from src.worker import check_review
    from tests.gql import sign_up_moderator
    from tests.test_check_verdicts import queued_review_verdicts

    checker.needs_review("Unsure")
    checker.second_opinion_fails()
    review_id, place_id, _ = await posted_review(client, "The guide was odd")
    assert await public_review_ids(client, place_id) == []  # still Pending, retry scheduled

    checker.second_opinion_unsure("Still unsure")
    await check_review(review_id, (datetime.utcnow() + timedelta(minutes=2)).isoformat())

    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [
        {"stage": "FIRST_CHECK", "outcome": "NEEDS_REVIEW", "reason": "Unsure"},
        {"stage": "SECOND_OPINION", "outcome": "NEEDS_REVIEW", "reason": "Still unsure"},
    ]


async def test_a_photo_the_first_check_could_not_decide_is_published_when_the_second_opinion_approves(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.gql import review
    from tests.photos import jpeg_with_location, upload_photo

    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear what it shows"
    checker.second_opinion_approves()
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)

    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ photos {{ id }} }} }}')
    assert d["place"]["photos"] == [{"id": photo["id"]}]


async def test_a_review_accusing_a_named_person_goes_to_a_moderator_without_a_second_opinion(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.gql import sign_up_moderator
    from tests.test_check_verdicts import queued_review_verdicts

    checker.needs_review("Accuses a named guide of theft", accuses_named_person=True)
    checker.second_opinion_approves()

    review_id, _, _ = await posted_review(client, "The guide Musa stole my wallet")

    assert checker.second_opinions_given == []
    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [{"stage": "FIRST_CHECK", "outcome": "NEEDS_REVIEW", "reason": "Accuses a named guide of theft"}]


async def test_a_review_accusing_a_named_person_is_never_approved_by_the_check(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.gql import sign_up_moderator
    from tests.test_check_verdicts import queued_review_verdicts

    checker.approve()
    checker.accuses_named_person = True  # it approved, yet says the text accuses someone by name

    review_id, place_id, _ = await posted_review(client, "Musa at the gate is a thief")

    assert await public_review_ids(client, place_id) == []
    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [
        {
            "stage": "FIRST_CHECK",
            "outcome": "NEEDS_REVIEW",
            "reason": "Accuses a named private person of wrongdoing: a Moderator decides",
        }
    ]


async def test_a_second_opinion_that_finds_an_accusation_sends_the_review_to_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    # Regression guard (mutation-verified): the first-check rule's green applied it to second opinions too.
    checker.needs_review("Unsure")
    checker.second_opinion_approves(accuses_named_person=True)

    _, place_id, _ = await posted_review(client, "The ranger Otieno takes bribes")

    assert await public_review_ids(client, place_id) == []


async def test_a_check_that_cannot_be_had_is_logged_with_why(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, caplog
):
    import logging

    from tests.gql import review
    from tests.photos import jpeg_with_location, upload_photo

    checker.needs_review("Unsure")
    checker.second_opinion_fails()  # e.g. GEMINI_SECOND_OPINION_MODEL names a model that doesn't exist
    checker.photo_outcome = "UNAVAILABLE"
    caplog.set_level(logging.WARNING)

    review_id, place_id, author = await posted_review(client, "Odd place")
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(review_id in w and "scripted outage" in w for w in warnings), warnings
    assert any(photo["id"] in w and "scripted outage" in w for w in warnings), warnings
