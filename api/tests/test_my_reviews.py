"""My Reviews: each Review names its Place, so a client can list them without asking for each Place."""

import httpx

from tests.gql import create_place, data, gql, review, sign_up


async def test_each_of_my_reviews_names_its_place(client: httpx.AsyncClient):
    discoverer, author = await sign_up(client), await sign_up(client)
    camp = await create_place(client, discoverer, name="Buffalo Camp Test")
    market = await create_place(client, discoverer, name="City Market Test")
    await review(client, author, camp, safety=4)
    await review(client, author, market, safety=2)

    d = await data(client, "{ myReviews { placeId placeName } }", token=author)

    assert sorted((r["placeId"], r["placeName"]) for r in d["myReviews"]) == sorted(
        [(camp, "Buffalo Camp Test"), (market, "City Market Test")]
    )


async def test_place_names_are_loaded_in_one_query(client: httpx.AsyncClient, statements: list[str]):
    # Regression guard (mutation-verified with DataLoader batches of one): no query per Review.
    discoverer, author = await sign_up(client), await sign_up(client)
    for _ in range(3):
        await review(client, author, await create_place(client, discoverer), safety=4)
    statements.clear()

    d = await data(client, "{ myReviews { placeName } }", token=author)

    assert len(d["myReviews"]) == 3
    assert len([s for s in statements if "FROM places" in s]) == 1


async def test_my_reviews_refuses_a_limit_outside_one_to_fifty(client: httpx.AsyncClient):
    token = await sign_up(client)

    for limit in (-1, 0, 51):
        body = await gql(client, f"{{ myReviews(limit: {limit}) {{ id }} }}", token=token)

        assert body["errors"][0]["message"] == "limit must be between 1 and 50"
