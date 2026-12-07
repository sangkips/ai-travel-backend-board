"""Check Verdicts: what the Automated Check decided and why, kept for Moderators (docs/adr/0006)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, review, sign_up, sign_up_moderator
from tests.photos import jpeg_with_location, upload_photo


async def review_with_text(client: httpx.AsyncClient, text: str = "The guide overcharged us") -> str:
    """A Review with text, checked by the (scripted) Automated Check as it is posted; returns its id."""
    place_id = await create_place(client, await sign_up(client))
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 2, tourismType: NATURE,'
        f' text: "{text}"}}) {{ id }} }}',
        token=await sign_up(client),
    )
    return d["createReview"]["id"]


async def queued_review_verdicts(client: httpx.AsyncClient, moderator: str, review_id: str) -> list[dict] | None:
    """The Check Verdicts on a queued Review, paging through the queue; None if it isn't queued."""
    offset = 0
    while True:
        d = await data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ reviews {{ review {{ id }}"
            " checkVerdicts { stage outcome reason } } } }",
            token=moderator,
        )
        page = d["moderatorQueue"]["reviews"]
        found = next((q for q in page if q["review"]["id"] == review_id), None)
        if found or not page:
            return found and found["checkVerdicts"]
        offset += len(page)


async def queued_photo_verdicts(client: httpx.AsyncClient, moderator: str, photo_id: str) -> list[dict] | None:
    """The Check Verdicts on a queued Photo, paging through the queue; None if it isn't queued."""
    offset = 0
    while True:
        d = await data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ photos {{ photo {{ id }}"
            " checkVerdicts { stage outcome reason } } } }",
            token=moderator,
        )
        page = d["moderatorQueue"]["photos"]
        found = next((q for q in page if q["photo"]["id"] == photo_id), None)
        if found or not page:
            return found and found["checkVerdicts"]
        offset += len(page)


async def test_a_moderator_sees_why_the_automated_check_could_not_decide_a_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.needs_review("Accuses a named guide of theft")

    review_id = await review_with_text(client)

    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [
        {"stage": "FIRST_CHECK", "outcome": "NEEDS_REVIEW", "reason": "Accuses a named guide of theft"},
        {"stage": "SECOND_OPINION", "outcome": "NEEDS_REVIEW", "reason": "Accuses a named guide of theft"},
    ]


async def test_a_moderator_sees_why_the_automated_check_could_not_decide_a_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "A face is clearly visible"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)

    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    verdicts = await queued_photo_verdicts(client, await sign_up_moderator(client), photo["id"])
    assert verdicts == [
        {"stage": "FIRST_CHECK", "outcome": "NEEDS_REVIEW", "reason": "A face is clearly visible"},
        {"stage": "SECOND_OPINION", "outcome": "NEEDS_REVIEW", "reason": "A face is clearly visible"},
    ]


async def test_the_queue_loads_every_items_check_verdicts_in_one_query_each(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, statements: list[str]
):
    # Regression guard (mutation-verified): the Queue batched them from the first green.
    checker.needs_review("Unsure")
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unsure"
    for _ in range(3):
        await review_with_text(client)
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    for _ in range(3):
        await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    moderator = await sign_up_moderator(client)
    statements.clear()

    await data(
        client,
        "{ moderatorQueue(limit: 50) { reviews { checkVerdicts { reason } } photos { checkVerdicts { reason } } } }",
        token=moderator,
    )

    verdict_queries = [s for s in statements if "FROM check_verdicts" in s]
    assert len(verdict_queries) == 2, verdict_queries  # one for the Reviews, one for the Photos


async def test_a_check_that_outlives_its_lease_does_not_decide_a_review_twice(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    import asyncio
    from datetime import datetime, timedelta

    from src.worker import check_review

    checker.fail()  # stays Pending, retry due in a minute
    review_id = await review_with_text(client)
    checker.needs_review("Unsure")
    checker.delay = 0.5
    soon, after_the_lease = datetime.utcnow() + timedelta(minutes=2), datetime.utcnow() + timedelta(minutes=10)

    slow = asyncio.create_task(check_review(review_id, soon.isoformat()))
    await asyncio.sleep(0.2)  # the slow check holds the Review, past its lease by the second one's clock
    await check_review(review_id, after_the_lease.isoformat())
    await slow

    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [
        {"stage": "FIRST_CHECK", "outcome": "NEEDS_REVIEW", "reason": "Unsure"},
        {"stage": "SECOND_OPINION", "outcome": "NEEDS_REVIEW", "reason": "Unsure"},
    ]


async def test_a_moderator_sees_that_the_automated_check_gave_up_on_a_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from datetime import datetime, timedelta

    from src.worker import check_review

    checker.fail()
    review_id = await review_with_text(client)

    await check_review(review_id, (datetime.utcnow() + timedelta(hours=25)).isoformat())

    verdicts = await queued_review_verdicts(client, await sign_up_moderator(client), review_id)
    assert verdicts == [
        {
            "stage": "FIRST_CHECK",
            "outcome": "NEEDS_REVIEW",
            "reason": "The Automated Check was unavailable for 24 hours",
        }
    ]


async def test_a_moderator_sees_that_the_automated_check_gave_up_on_a_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from datetime import datetime, timedelta

    from src.worker import process_photo

    checker.photo_outcome = "UNAVAILABLE"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    await process_photo(photo["id"], (datetime.utcnow() + timedelta(hours=25)).isoformat())

    verdicts = await queued_photo_verdicts(client, await sign_up_moderator(client), photo["id"])
    assert verdicts == [
        {
            "stage": "FIRST_CHECK",
            "outcome": "NEEDS_REVIEW",
            "reason": "The Automated Check was unavailable for 24 hours",
        }
    ]


async def test_a_queue_page_past_the_end_asks_for_no_check_verdicts(client: httpx.AsyncClient, statements: list[str]):
    moderator = await sign_up_moderator(client)
    statements.clear()

    d = await data(
        client,
        "{ moderatorQueue(limit: 50, offset: 1000000) { reviews { checkVerdicts { reason } }"
        " photos { checkVerdicts { reason } } } }",
        token=moderator,
    )

    assert d["moderatorQueue"] == {"reviews": [], "photos": []}
    assert [s for s in statements if "FROM check_verdicts" in s] == []
