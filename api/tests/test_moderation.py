"""Moderation Status rules, driven through the GraphQL API (see GLOSSARY.md, docs/adr/0002)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, review, sign_up


async def _review_with_text(client: httpx.AsyncClient, token: str, place_id: str, text: str, safety: int = 4) -> dict:
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: {safety}, tourismType: NATURE,'
        f' text: "{text}"}}) {{ id moderationStatus moderationReason }} }}',
        token=token,
    )
    return d["createReview"]


async def _visible_review_ids(client: httpx.AsyncClient, place_id: str, token: str | None = None) -> set[str]:
    d = await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ id }} }}', token=token)
    return {r["id"] for r in d["placeReviews"]}


async def test_a_review_with_text_waits_pending_for_its_automated_check(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.fail()
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    author = await sign_up(client)

    pending = await _review_with_text(client, author, place_id, "Lovely camp")

    assert pending["moderationStatus"] == "PENDING"
    assert pending["id"] in await _visible_review_ids(client, place_id, token=author)
    assert pending["id"] not in await _visible_review_ids(client, place_id, token=discoverer)
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ totalReviews }} }}')
    assert d["place"]["totalReviews"] == 0


async def test_an_approved_review_is_public(client: httpx.AsyncClient, checker: ScriptedChecker):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)

    approved = await _review_with_text(client, await sign_up(client), place_id, "Friendly rangers")

    assert approved["moderationStatus"] == "APPROVED"
    assert approved["id"] in await _visible_review_ids(client, place_id, token=discoverer)
    assert checker.checked_texts == ["Friendly rangers"]


async def test_a_rejected_review_is_hidden_and_its_author_is_told_why(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.reject("Contains a phone number")
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)

    rejected = await _review_with_text(client, await sign_up(client), place_id, "Call 0712 345 678")

    assert rejected == {**rejected, "moderationStatus": "REJECTED", "moderationReason": "Contains a phone number"}
    assert rejected["id"] not in await _visible_review_ids(client, place_id, token=discoverer)


async def test_a_review_without_text_is_approved_without_a_check(client: httpx.AsyncClient, checker: ScriptedChecker):
    checker.fail()  # would leave anything it saw Pending
    place_id = await create_place(client, await sign_up(client))

    await review(client, await sign_up(client), place_id, safety=5)

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ totalReviews }} }}')
    assert d["place"]["totalReviews"] == 1
    assert checker.checked_texts == []


async def test_only_approved_reviews_count_toward_ratings(client: httpx.AsyncClient, checker: ScriptedChecker):
    place_id = await create_place(client, await sign_up(client))
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5)
    checker.reject("Spam")
    for _ in range(3):
        await _review_with_text(client, await sign_up(client), place_id, "BUY CHEAP SAFARI", safety=1)

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ safetyLabel averageSafetyScore totalReviews }} }}')
    assert d["place"] == {"safetyLabel": "SAFE", "averageSafetyScore": 5.0, "totalReviews": 3}


async def test_the_discoverer_is_notified_only_once_a_review_is_approved(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    checker.reject("Abusive")
    await _review_with_text(client, await sign_up(client), place_id, "rude words")
    checker.approve()
    approved = await _review_with_text(client, await sign_up(client), place_id, "Great view")

    d = await data(client, "{ notifications { reviewId } }", token=discoverer)
    assert [n["reviewId"] for n in d["notifications"]] == [approved["id"]]


async def test_only_approved_reviews_can_be_voted_on(client: httpx.AsyncClient, checker: ScriptedChecker):
    checker.fail()
    place_id = await create_place(client, await sign_up(client))
    pending = await _review_with_text(client, await sign_up(client), place_id, "Nice")

    from tests.gql import gql

    body = await gql(
        client,
        f'mutation {{ voteReview(data: {{reviewId: "{pending["id"]}", isUpvote: true}}) {{ id }} }}',
        token=await sign_up(client),
    )
    assert "not found" in body["errors"][0]["message"].lower()


async def test_a_review_is_saved_even_if_its_check_cannot_be_queued(
    client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch
):
    import src.worker

    async def queue_down(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    monkeypatch.setattr(src.worker.check_review, "kiq", queue_down)
    author = await sign_up(client)
    place_id = await create_place(client, author)

    created = await _review_with_text(client, author, place_id, "Saved anyway")

    assert created["moderationStatus"] == "PENDING"  # the sweeper will queue it later


async def test_approving_a_review_that_changes_the_label_alerts_watchers(client: httpx.AsyncClient):
    import json

    import redis.asyncio as redis

    from src.events import place_security_channel
    from src.settings import settings

    place_id = await create_place(client, await sign_up(client))
    for _ in range(2):
        await review(client, await sign_up(client), place_id, safety=5)

    watcher = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    pubsub = watcher.pubsub()
    await pubsub.subscribe(place_security_channel(place_id))
    await pubsub.get_message(timeout=1)  # subscription confirmation
    try:
        await review(client, await sign_up(client), place_id, safety=5)  # third rating: UNRATED → SAFE
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=2)
    finally:
        await pubsub.aclose()
        await watcher.aclose()

    assert message is not None
    assert json.loads(message["data"])["safety_label"] == "SAFE"


async def test_a_review_without_text_is_public_at_once_without_waiting_for_the_worker(
    client: httpx.AsyncClient, monkeypatch
):
    import src.worker

    async def queue_down(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    monkeypatch.setattr(src.worker.check_review, "kiq", queue_down)
    author = await sign_up(client)
    place_id = await create_place(client, author)

    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 5, tourismType: NATURE}})'
        f" {{ moderationStatus }} }}",
        token=author,
    )
    assert d["createReview"]["moderationStatus"] == "APPROVED"


async def test_an_author_can_list_more_than_twenty_of_their_reviews(client: httpx.AsyncClient):
    author = await sign_up(client)
    place_id = await create_place(client, author)
    for _ in range(25):
        await review(client, author, place_id, safety=4)

    d = await data(client, "{ myReviews(limit: 30) { id } }", token=author)
    assert len(d["myReviews"]) == 25


async def test_a_review_still_succeeds_when_live_events_cannot_be_sent(client: httpx.AsyncClient, monkeypatch):
    import redis.asyncio as redis

    async def valkey_down(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    monkeypatch.setattr(redis.Redis, "publish", valkey_down)

    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 5, tourismType: NATURE}})'
        f" {{ moderationStatus }} }}",
        token=await sign_up(client),
    )
    assert d["createReview"]["moderationStatus"] == "APPROVED"


async def test_a_stalled_queue_does_not_hang_review_submission(
    client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch
):
    import asyncio

    import src.worker

    async def queue_stalled(*args, **kwargs):
        await asyncio.sleep(3600)

    monkeypatch.setattr(src.worker.check_review, "kiq", queue_stalled)
    author = await sign_up(client)
    place_id = await create_place(client, author)

    created = await asyncio.wait_for(_review_with_text(client, author, place_id, "Stalled queue"), timeout=10)

    assert created["moderationStatus"] == "PENDING"  # the sweeper will queue it later


async def test_the_author_is_notified_when_the_automated_check_rejects_their_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.reject("Contains a phone number")
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)

    rejected = await _review_with_text(client, author, place_id, "Call 0712 345 678")

    d = await data(client, "{ notifications { kind reviewId reason } }", token=author)
    assert d["notifications"] == [
        {"kind": "REVIEW_REJECTED", "reviewId": rejected["id"], "reason": "Contains a phone number"}
    ]
