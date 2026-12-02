"""Worker tasks, called directly: Automated Check retries, the sweeper, and the nightly refresh."""

import asyncio
import json
from datetime import date, datetime, timedelta

import httpx
import redis.asyncio as redis

from src.events import place_security_channel
from src.settings import settings
from src.worker import check_review, refresh_all_place_ratings, sweep_pending_reviews
from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, review, sign_up


async def _pending_review(client: httpx.AsyncClient, checker: ScriptedChecker) -> tuple[str, str]:
    """Create a Review with text whose first check fails; return (review id, author token)."""
    checker.fail()
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        f' text: "Quiet and clean"}}) {{ id moderationStatus }} }}',
        token=author,
    )
    assert d["createReview"]["moderationStatus"] == "PENDING"
    return d["createReview"]["id"], author


async def _status(client: httpx.AsyncClient, author: str, review_id: str) -> dict:
    d = await data(client, "{ myReviews { id moderationStatus moderationReason } }", token=author)
    return next(r for r in d["myReviews"] if r["id"] == review_id)


def _later(**delta: float) -> str:
    return (datetime.utcnow() + timedelta(**delta)).isoformat()


async def test_a_failed_check_is_retried_once_its_retry_time_comes(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, author = await _pending_review(client, checker)
    checker.approve()

    assert review_id not in await sweep_pending_reviews(_later(seconds=30))
    assert (await _status(client, author, review_id))["moderationStatus"] == "PENDING"

    assert review_id in await sweep_pending_reviews(_later(minutes=2))
    assert (await _status(client, author, review_id))["moderationStatus"] == "APPROVED"


async def test_retries_back_off(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, author = await _pending_review(client, checker)  # attempt 1 failed: retry after 1 minute
    await check_review(review_id, _later(minutes=2))  # attempt 2 fails: retry after 5 minutes

    assert review_id not in await sweep_pending_reviews(_later(minutes=4))
    assert review_id in await sweep_pending_reviews(_later(minutes=8))


async def test_a_review_the_check_cannot_reach_for_a_day_goes_to_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, author = await _pending_review(client, checker)

    await check_review(review_id, _later(hours=25))

    status = await _status(client, author, review_id)
    assert status["moderationStatus"] == "NEEDS_REVIEW"
    assert "unavailable" in status["moderationReason"].lower()


async def test_a_lost_check_job_is_picked_up_by_the_sweeper(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, author = await _pending_review(client, checker)
    checker.needs_review("Mentions a person by full name")

    await sweep_pending_reviews(_later(minutes=3))

    assert await _status(client, author, review_id) == {
        "id": review_id,
        "moderationStatus": "NEEDS_REVIEW",
        "moderationReason": "Mentions a person by full name",
    }


async def test_checking_an_already_decided_review_changes_nothing(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, author = await _pending_review(client, checker)
    checker.reject("Spam")
    await check_review(review_id, _later(minutes=2))

    checker.approve()
    await check_review(review_id, _later(minutes=10))

    assert (await _status(client, author, review_id))["moderationStatus"] == "REJECTED"


async def test_the_nightly_refresh_ages_ratings_out_of_the_window(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    long_ago = (date.today() - timedelta(days=730)).isoformat()
    last_winter = (date.today() - timedelta(days=300)).isoformat()
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=1, visited_on=long_ago)
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5, visited_on=last_winter)
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ safetyLabel }} }}')
    assert d["place"]["safetyLabel"] == "SAFE"

    # 100 days on, last winter's visits are over a year old: all six count again.
    await refresh_all_place_ratings((date.today() + timedelta(days=100)).isoformat())

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ safetyLabel averageSafetyScore }} }}')
    assert d["place"] == {"safetyLabel": "CAUTION", "averageSafetyScore": 3.0}


async def test_a_review_is_only_checked_once_even_if_queued_twice(client: httpx.AsyncClient, checker: ScriptedChecker):
    checker.fail()
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        f' text: "Quiet and clean"}}) {{ id }} }}',
        token=await sign_up(client),
    )
    review_id = d["createReview"]["id"]
    checker.approve()
    checker.delay = 0.2
    checker.checked_texts.clear()

    await asyncio.gather(check_review(review_id, _later(minutes=2)), check_review(review_id, _later(minutes=2)))

    assert checker.checked_texts == ["Quiet and clean"]
    d = await data(client, "{ notifications { reviewId } }", token=discoverer)
    assert [n["reviewId"] for n in d["notifications"]] == [review_id]


async def test_an_unexpected_checker_error_is_retried_like_an_outage(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, author = await _pending_review(client, checker)
    checker.explode()

    await check_review(review_id, _later(minutes=2))  # attempt 2 explodes: retry after 5 minutes
    assert review_id not in await sweep_pending_reviews(_later(minutes=4))

    await check_review(review_id, _later(hours=25))
    assert (await _status(client, author, review_id))["moderationStatus"] == "NEEDS_REVIEW"


async def test_the_nightly_refresh_alerts_watchers_when_a_label_changes(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    long_ago = (date.today() - timedelta(days=730)).isoformat()
    last_winter = (date.today() - timedelta(days=300)).isoformat()
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=1, visited_on=long_ago)
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5, visited_on=last_winter)

    watcher = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    pubsub = watcher.pubsub()
    await pubsub.subscribe(place_security_channel(place_id))
    await pubsub.get_message(timeout=1)  # subscription confirmation
    try:
        await refresh_all_place_ratings((date.today() + timedelta(days=100)).isoformat())
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=2)
    finally:
        await pubsub.aclose()
        await watcher.aclose()

    assert message is not None
    assert json.loads(message["data"])["safety_label"] == "CAUTION"


async def test_a_review_whose_first_check_job_was_lost_waits_out_the_grace_period(
    client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch
):
    import src.worker

    async def job_lost(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    with monkeypatch.context() as patch:
        patch.setattr(src.worker.check_review, "kiq", job_lost)
        place_id = await create_place(client, await sign_up(client))
        author = await sign_up(client)
        d = await data(
            client,
            f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
            f' text: "Lost job"}}) {{ id }} }}',
            token=author,
        )
    review_id = d["createReview"]["id"]

    assert review_id not in await sweep_pending_reviews(_later(minutes=1))  # its first job may still be on the way
    assert review_id in await sweep_pending_reviews(_later(minutes=3))
    assert (await _status(client, author, review_id))["moderationStatus"] == "APPROVED"


async def test_the_sweeper_leaves_a_review_alone_while_its_check_is_running(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, _ = await _pending_review(client, checker)  # retry due after 1 minute
    checker.approve()
    checker.delay = 0.5

    running = asyncio.create_task(check_review(review_id, _later(minutes=2)))
    await asyncio.sleep(0.2)  # the check has claimed the review and is waiting on the checker
    swept = await sweep_pending_reviews(_later(minutes=3))
    await running

    assert review_id not in swept


async def test_the_sweeper_queues_the_longest_overdue_checks_first(client: httpx.AsyncClient, checker: ScriptedChecker):
    # Only 100 are taken per sweep, so ordering decides who waits when there's a backlog.
    overdue_longest, _ = await _pending_review(client, checker)  # retry due in 1 minute
    overdue_less, _ = await _pending_review(client, checker)
    await check_review(overdue_less, _later(minutes=2))  # fails again: retry due in 2 + 5 minutes
    checker.approve()

    swept = await sweep_pending_reviews(_later(minutes=10))

    assert swept.index(overdue_longest) < swept.index(overdue_less)


async def test_the_nightly_refresh_stays_quiet_when_a_label_is_unchanged(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5)

    watcher = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    pubsub = watcher.pubsub()
    await pubsub.subscribe(place_security_channel(place_id))
    await pubsub.get_message(timeout=1)  # subscription confirmation
    try:
        await refresh_all_place_ratings()
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
    finally:
        await pubsub.aclose()
        await watcher.aclose()

    assert message is None


async def test_a_duplicate_check_job_waits_for_the_retry_time(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, author = await _pending_review(client, checker)  # failed once: retry due in 1 minute
    checker.approve()
    checker.checked_texts.clear()

    await check_review(review_id, _later(seconds=30))  # e.g. a second queued copy of the job

    assert checker.checked_texts == []
    assert (await _status(client, author, review_id))["moderationStatus"] == "PENDING"


async def test_two_reviews_approved_at_once_both_count(client: httpx.AsyncClient, checker: ScriptedChecker):
    checker.fail()
    place_id = await create_place(client, await sign_up(client))
    review_ids = []
    for _ in range(2):
        d = await data(
            client,
            f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
            f' text: "Fine"}}) {{ id }} }}',
            token=await sign_up(client),
        )
        review_ids.append(d["createReview"]["id"])
    checker.approve()

    await asyncio.gather(*(check_review(review_id, _later(minutes=2)) for review_id in review_ids))

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ totalReviews }} }}')
    assert d["place"]["totalReviews"] == 2


async def test_the_nightly_refresh_finishes_even_if_live_events_cannot_be_sent(client: httpx.AsyncClient, monkeypatch):
    place_id = await create_place(client, await sign_up(client))
    long_ago = (date.today() - timedelta(days=730)).isoformat()
    last_winter = (date.today() - timedelta(days=300)).isoformat()
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=1, visited_on=long_ago)
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5, visited_on=last_winter)

    async def valkey_down(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    monkeypatch.setattr(redis.Redis, "publish", valkey_down)
    await refresh_all_place_ratings((date.today() + timedelta(days=100)).isoformat())

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ safetyLabel }} }}')
    assert d["place"]["safetyLabel"] == "CAUTION"


async def test_a_review_whose_approval_keeps_failing_goes_to_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch
):
    from src.repositories.place_repository import PlaceRepository

    review_id, author = await _pending_review(client, checker)
    checker.approve()

    async def broken_refresh(*args, **kwargs):
        raise RuntimeError("aggregate refresh failed")

    monkeypatch.setattr(PlaceRepository, "refresh_aggregates", broken_refresh)

    await check_review(review_id, _later(minutes=2))  # verdict reached, approval fails: counts as a failed attempt
    assert (await _status(client, author, review_id))["moderationStatus"] == "PENDING"
    assert review_id not in await sweep_pending_reviews(_later(minutes=4))  # backing off like any failure

    await check_review(review_id, _later(hours=25))
    assert (await _status(client, author, review_id))["moderationStatus"] == "NEEDS_REVIEW"


async def test_a_review_decided_on_its_first_check_is_never_checked_again(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.reject("Spam")
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        f' text: "Cheap tours here"}}) {{ id moderationStatus }} }}',
        token=author,
    )
    review_id = d["createReview"]["id"]
    assert d["createReview"]["moderationStatus"] == "REJECTED"

    checker.approve()
    await check_review(review_id, _later(minutes=3))  # e.g. a duplicate job

    assert (await _status(client, author, review_id))["moderationStatus"] == "REJECTED"
