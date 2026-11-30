"""Aspect Rating rules, driven through the GraphQL API (see GLOSSARY.md)."""

from datetime import date, timedelta

import httpx

from tests.gql import create_place, data, place_aspect, review, sign_up

TWO_YEARS_AGO = (date.today() - timedelta(days=730)).isoformat()
LAST_MONTH = (date.today() - timedelta(days=30)).isoformat()


async def test_an_aspect_has_no_average_until_three_people_rate_it(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))

    await review(client, await sign_up(client), place_id, safety=4, foodRating=5)
    await review(client, await sign_up(client), place_id, safety=4, foodRating=4)
    await review(client, await sign_up(client), place_id, safety=4)  # skipped Food
    assert await place_aspect(client, place_id, "FOOD") == {"average": None, "ratingCount": 2}

    await review(client, await sign_up(client), place_id, safety=4, foodRating=3)
    assert await place_aspect(client, place_id, "FOOD") == {"average": 4.0, "ratingCount": 3}


async def test_every_aspect_is_reported(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ aspects {{ aspect }} }} }}')
    assert [a["aspect"] for a in d["place"]["aspects"]] == [
        "SAFETY",
        "FOOD",
        "CLEANLINESS",
        "VALUE",
        "ACCESSIBILITY",
        "TRANSPORT",
    ]


async def test_skipping_an_aspect_keeps_your_earlier_rating_of_it(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    regular = await sign_up(client)

    await review(client, regular, place_id, safety=4, visited_on=LAST_MONTH, cleanlinessRating=1)
    await review(client, regular, place_id, safety=4)  # today, didn't rate Cleanliness
    await review(client, await sign_up(client), place_id, safety=4, cleanlinessRating=4)
    await review(client, await sign_up(client), place_id, safety=4, cleanlinessRating=4)

    assert await place_aspect(client, place_id, "CLEANLINESS") == {"average": 3.0, "ratingCount": 3}


async def test_only_a_users_latest_rating_of_an_aspect_counts(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    regular = await sign_up(client)

    await review(client, regular, place_id, safety=4, visited_on=LAST_MONTH, valueRating=1)
    await review(client, regular, place_id, safety=4, valueRating=5)
    await review(client, await sign_up(client), place_id, safety=4, valueRating=5)
    await review(client, await sign_up(client), place_id, safety=4, valueRating=2)

    assert await place_aspect(client, place_id, "VALUE") == {"average": 4.0, "ratingCount": 3}


async def test_recent_ratings_decide_an_aspect(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=4, visited_on=TWO_YEARS_AGO, transportRating=1)
    for _ in range(3):
        await review(client, await sign_up(client), place_id, safety=4, visited_on=LAST_MONTH, transportRating=5)

    assert await place_aspect(client, place_id, "TRANSPORT") == {"average": 5.0, "ratingCount": 3}


async def test_a_review_shows_its_aspect_ratings(client: httpx.AsyncClient):
    token = await sign_up(client)
    place_id = await create_place(client, token)

    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        f" accessibilityRating: 2}}) {{ safetyScore foodRating accessibilityRating }} }}",
        token=token,
    )
    assert d["createReview"] == {"safetyScore": 4, "foodRating": None, "accessibilityRating": 2}
