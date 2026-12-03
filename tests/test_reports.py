"""Reports: users flag a Review or Photo; at 3 it is hidden for a Moderator (see GLOSSARY.md: Report)."""

import asyncio
import json

import httpx
import redis.asyncio as redis

from src.events import place_security_channel
from src.settings import settings
from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, place_safety, review, sign_up


async def report_review(client: httpx.AsyncClient, token: str, review_id: str, reason: str = "SPAM") -> dict:
    """Report a Review; returns the raw GraphQL body."""
    resp = await client.post(
        "/graphql",
        json={"query": f'mutation {{ reportReview(reviewId: "{review_id}", reason: {reason}) }}'},
        headers={"Authorization": f"Bearer {token}"},
    )
    return resp.json()


async def public_review_ids(client: httpx.AsyncClient, place_id: str) -> set[str]:
    d = await data(client, f'{{ placeReviews(placeId: "{place_id}", limit: 100) {{ id }} }}')
    return {r["id"] for r in d["placeReviews"]}


async def test_a_review_reported_by_three_users_is_hidden_for_a_moderator(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)

    for _ in range(3):
        assert not (await report_review(client, await sign_up(client), review_id)).get("errors")

    assert review_id not in await public_review_ids(client, place_id)
    mine = await data(client, "{ myReviews { id moderationStatus } }", token=author)
    assert {"id": review_id, "moderationStatus": "NEEDS_REVIEW"} in mine["myReviews"]


async def test_a_hidden_review_stops_counting_toward_the_place_ratings(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_ids = [await review(client, await sign_up(client), place_id, safety=1) for _ in range(3)]
    assert (await place_safety(client, place_id))["safetyLabel"] == "AVOID"

    for _ in range(3):
        await report_review(client, await sign_up(client), review_ids[0])

    assert (await place_safety(client, place_id))["safetyLabel"] == "UNRATED"


async def test_one_user_reporting_again_does_not_count_twice(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=4)
    reporter = await sign_up(client)

    replies = [await report_review(client, reporter, review_id) for _ in range(3)]

    assert [r["errors"][0]["message"] for r in replies[1:]] == ["You've already reported this Review"] * 2
    assert review_id in await public_review_ids(client, place_id)


async def test_authors_cannot_report_their_own_review(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)

    reply = await report_review(client, author, review_id)

    assert reply["errors"][0]["message"] == "You can't report your own Review"


async def test_only_public_reviews_can_be_reported(client: httpx.AsyncClient, checker: ScriptedChecker):
    checker.fail()  # the Automated Check is unavailable, so a Review with text stays Pending
    place_id = await create_place(client, await sign_up(client))
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        ' text: "Quiet"}) { id moderationStatus } }',
        token=await sign_up(client),
    )
    assert d["createReview"]["moderationStatus"] == "PENDING"
    review_id = d["createReview"]["id"]

    reply = await report_review(client, await sign_up(client), review_id)

    assert reply["errors"][0]["message"] == f"Review {review_id} not found"


async def test_three_reports_at_the_same_moment_still_hide_the_review(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=4)
    reporters = [await sign_up(client) for _ in range(3)]

    await asyncio.gather(*(report_review(client, r, review_id) for r in reporters))

    assert review_id not in await public_review_ids(client, place_id)


async def test_hiding_a_review_that_changes_the_safety_label_alerts_watchers(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_ids = [await review(client, await sign_up(client), place_id, safety=1) for _ in range(3)]
    reporters = [await sign_up(client) for _ in range(3)]
    watcher = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    pubsub = watcher.pubsub()
    await pubsub.subscribe(place_security_channel(place_id))
    await pubsub.get_message(timeout=1)  # subscription confirmation
    try:
        for reporter in reporters:
            await report_review(client, reporter, review_ids[0])
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=2)
    finally:
        await pubsub.aclose()
        await watcher.aclose()

    assert message is not None
    assert json.loads(message["data"])["safety_label"] == "UNRATED"
