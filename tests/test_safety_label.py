"""Safety Label rules, driven through the GraphQL API.

See GLOSSARY.md: a Place is Unrated until it has enough Safety ratings,
only each user's latest Review counts, and recent visits take precedence.
"""

from datetime import date, timedelta

import httpx

from tests.gql import create_place, gql, place_safety, review, sign_up

TWO_YEARS_AGO = (date.today() - timedelta(days=730)).isoformat()
LAST_MONTH = (date.today() - timedelta(days=30)).isoformat()


async def test_new_place_is_unrated(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)

    assert (await place_safety(client, place_id))["safetyLabel"] == "UNRATED"


async def test_place_is_labelled_from_the_third_safety_rating(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))

    await review(client, await sign_up(client), place_id, safety=5)
    await review(client, await sign_up(client), place_id, safety=4)
    assert (await place_safety(client, place_id))["safetyLabel"] == "UNRATED"

    await review(client, await sign_up(client), place_id, safety=3)
    assert (await place_safety(client, place_id)) == {
        "safetyLabel": "SAFE",
        "averageSafetyScore": 4.0,
    }


async def test_only_each_users_latest_review_counts(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    repeat_visitor = await sign_up(client)

    for _ in range(3):
        await review(client, repeat_visitor, place_id, safety=1)
    # Three reviews from one person are still just one opinion.
    assert (await place_safety(client, place_id))["safetyLabel"] == "UNRATED"

    await review(client, repeat_visitor, place_id, safety=1)
    await review(client, await sign_up(client), place_id, safety=5)
    await review(client, await sign_up(client), place_id, safety=4)

    # Counted: 1 (latest from repeat visitor), 5, 4 → 3.33, not 13/6 → Avoid.
    result = await place_safety(client, place_id)
    assert result["safetyLabel"] == "CAUTION"
    assert round(result["averageSafetyScore"], 2) == 3.33


async def test_recent_visits_decide_the_label(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=1, visited_on=TWO_YEARS_AGO)
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=5, visited_on=LAST_MONTH)

    assert (await place_safety(client, place_id)) == {
        "safetyLabel": "SAFE",
        "averageSafetyScore": 5.0,
    }


async def test_too_few_recent_visits_falls_back_to_all(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=1, visited_on=TWO_YEARS_AGO)
    await review(client, await sign_up(client), place_id, safety=5)  # visited today

    assert (await place_safety(client, place_id)) == {
        "safetyLabel": "AVOID",
        "averageSafetyScore": 2.0,
    }


async def test_a_visit_cannot_be_in_the_future(client: httpx.AsyncClient):
    token = await sign_up(client)
    place_id = await create_place(client, token)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    body = await gql(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4,'
        f' tourismType: NATURE, visitedOn: "{tomorrow}"}}) {{ id }} }}',
        token=token,
    )
    assert "future" in body["errors"][0]["message"].lower()
