"""The Moderator queue: everything that Needs Review, and Moderators' decisions on it."""

import httpx

from tests.gql import create_place, data, gql, place_safety, review, sign_up, sign_up_moderator
from tests.test_reports import public_review_ids, report_review


async def hidden_review(client: httpx.AsyncClient, reasons=("SPAM", "ABUSIVE", "SPAM")) -> tuple[str, str, str]:
    """An Approved Review hidden by Reports; returns (review id, place id, author token)."""
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    for reason in reasons:
        assert not (await report_review(client, await sign_up(client), review_id, reason)).get("errors")
    return review_id, place_id, author


async def queued_review(client: httpx.AsyncClient, token: str, review_id: str) -> dict | None:
    """The queue entry for ``review_id``, paging through the queue (other tests leave items in it)."""
    offset = 0
    while True:
        d = await data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ reviews {{ review {{ id moderationStatus }}"
            " reportReasons } } }",
            token=token,
        )
        page = d["moderatorQueue"]["reviews"]
        found = next((q for q in page if q["review"]["id"] == review_id), None)
        if found or not page:
            return found
        offset += len(page)


async def test_the_moderator_queue_lists_hidden_reviews_with_why_they_were_reported(client: httpx.AsyncClient):
    review_id, _, _ = await hidden_review(client)

    queued = await queued_review(client, await sign_up_moderator(client), review_id)

    assert queued is not None
    assert queued["review"]["moderationStatus"] == "NEEDS_REVIEW"
    assert sorted(queued["reportReasons"]) == ["ABUSIVE", "SPAM", "SPAM"]


async def test_only_moderators_see_the_queue(client: httpx.AsyncClient):
    body = await gql(client, "{ moderatorQueue { reviews { reportReasons } } }", token=await sign_up(client))

    assert body["errors"][0]["message"] == "Only Moderators can do that"


async def moderate_review(
    client: httpx.AsyncClient, token: str, review_id: str, decision: str, reason: str = ""
) -> dict:
    """Decide on a queued Review; returns the raw GraphQL body."""
    why = f', reason: "{reason}"' if reason else ""
    return await gql(
        client,
        f'mutation {{ moderateReview(reviewId: "{review_id}", decision: {decision}{why}) {{ id moderationStatus }} }}',
        token=token,
    )


async def test_a_moderator_restoring_a_hidden_review_makes_it_public_and_count_again(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_ids = [await review(client, await sign_up(client), place_id, safety=1) for _ in range(3)]
    for _ in range(3):
        await report_review(client, await sign_up(client), review_ids[0])
    moderator = await sign_up_moderator(client)

    body = await moderate_review(client, moderator, review_ids[0], "APPROVE")

    assert body["data"]["moderateReview"]["moderationStatus"] == "APPROVED"
    assert review_ids[0] in await public_review_ids(client, place_id)
    assert (await place_safety(client, place_id))["safetyLabel"] == "AVOID"
    assert await queued_review(client, moderator, review_ids[0]) is None


async def test_restoring_a_review_does_not_notify_the_discoverer_again(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    review_id = await review(client, await sign_up(client), place_id, safety=4)
    for _ in range(3):
        await report_review(client, await sign_up(client), review_id)

    await moderate_review(client, await sign_up_moderator(client), review_id, "APPROVE")

    d = await data(client, "{ notifications { reviewId } }", token=discoverer)
    assert [n["reviewId"] for n in d["notifications"]] == [review_id]


async def test_a_moderator_rejecting_a_review_tells_its_author_why(client: httpx.AsyncClient):
    review_id, place_id, author = await hidden_review(client)

    moderator = await sign_up_moderator(client)

    await moderate_review(client, moderator, review_id, "REJECT", "Advertises a rival tour company")

    mine = await data(client, "{ myReviews { id moderationStatus moderationReason } }", token=author)
    assert {"id": review_id, "moderationStatus": "REJECTED", "moderationReason": "Advertises a rival tour company"} in (
        mine["myReviews"]
    )
    assert review_id not in await public_review_ids(client, place_id)


async def test_rejecting_needs_a_reason_for_the_author(client: httpx.AsyncClient):
    review_id, _, _ = await hidden_review(client)

    body = await moderate_review(client, await sign_up_moderator(client), review_id, "REJECT", "  ")

    assert body["errors"][0]["message"] == "Give a reason: the author is told why"


async def test_after_a_restore_it_takes_three_new_reports_to_hide_the_review_again(client: httpx.AsyncClient):
    review_id, place_id, _ = await hidden_review(client)
    await moderate_review(client, await sign_up_moderator(client), review_id, "APPROVE")

    await report_review(client, await sign_up(client), review_id)

    assert review_id in await public_review_ids(client, place_id)


async def test_only_moderators_can_decide(client: httpx.AsyncClient):
    # Regression guard: decisions use the same Moderator check as the queue.
    review_id, place_id, _ = await hidden_review(client)

    body = await moderate_review(client, await sign_up(client), review_id, "APPROVE")

    assert body["errors"][0]["message"] == "Only Moderators can do that"
    assert review_id not in await public_review_ids(client, place_id)


async def test_the_author_is_notified_when_a_moderator_rejects_their_review(client: httpx.AsyncClient):
    review_id, _, author = await hidden_review(client)

    await moderate_review(client, await sign_up_moderator(client), review_id, "REJECT", "Contains a phone number")

    d = await data(client, "{ notifications { kind reviewId reason } }", token=author)
    assert d["notifications"] == [
        {"kind": "REVIEW_REJECTED", "reviewId": review_id, "reason": "Contains a phone number"}
    ]


async def test_queue_pages_hold_at_most_fifty_items(client: httpx.AsyncClient):
    body = await gql(
        client, "{ moderatorQueue(limit: 51) { reviews { reportReasons } } }", token=await sign_up_moderator(client)
    )

    assert body["errors"][0]["message"] == "limit must be between 1 and 50"


async def test_queue_offsets_cannot_be_negative(client: httpx.AsyncClient):
    body = await gql(
        client, "{ moderatorQueue(offset: -1) { reviews { reportReasons } } }", token=await sign_up_moderator(client)
    )

    assert body["errors"][0]["message"] == "offset can't be negative"


async def test_moderators_cannot_decide_on_their_own_review(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    moderator = await sign_up_moderator(client)
    review_id = await review(client, moderator, place_id, safety=4)
    for _ in range(3):
        await report_review(client, await sign_up(client), review_id)

    body = await moderate_review(client, moderator, review_id, "APPROVE")

    assert body["errors"][0]["message"] == "Another Moderator must decide on your own content"
    assert review_id not in await public_review_ids(client, place_id)


async def test_the_queue_shows_only_the_reports_since_the_last_decision(client: httpx.AsyncClient):
    review_id, _, _ = await hidden_review(client, reasons=("SPAM", "SPAM", "SPAM"))
    moderator = await sign_up_moderator(client)
    await moderate_review(client, moderator, review_id, "APPROVE")
    for _ in range(3):
        await report_review(client, await sign_up(client), review_id, "PERSONAL_INFO")

    queued = await queued_review(client, moderator, review_id)

    assert queued is not None
    assert queued["reportReasons"] == ["PERSONAL_INFO"] * 3
