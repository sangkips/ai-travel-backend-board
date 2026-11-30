"""Place Kind and Parent Place rules, driven through the GraphQL API (see GLOSSARY.md)."""

import httpx

from tests.gql import create_place, data, gql, review, sign_up


async def test_a_place_has_a_kind(client: httpx.AsyncClient):
    token = await sign_up(client)
    place_id = await create_place(client, token, kind="CAMP_LODGE")

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ kind }} }}')
    assert d["place"]["kind"] == "CAMP_LODGE"


async def test_a_place_cannot_be_added_without_a_kind(client: httpx.AsyncClient):
    token = await sign_up(client)

    body = await gql(
        client,
        'mutation { createPlace(data: {name: "Kindless", lat: -1.5, lng: 35.1}) { id } }',
        token=token,
    )
    assert "kind" in body["errors"][0]["message"]


async def test_a_place_can_sit_inside_a_parent_place(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=mara)

    d = await data(client, f'{{ place(placeId: "{camp}") {{ parentPlace {{ id }} }} }}')
    assert d["place"]["parentPlace"]["id"] == mara

    d = await data(client, f'{{ place(placeId: "{mara}") {{ parentPlace {{ id }} childPlaces {{ id }} }} }}')
    assert d["place"]["parentPlace"] is None
    assert [c["id"] for c in d["place"]["childPlaces"]] == [camp]


async def test_a_parent_place_cannot_be_unknown(client: httpx.AsyncClient):
    token = await sign_up(client)

    body = await gql(
        client,
        'mutation { createPlace(data: {name: "Orphan", lat: -1.5, lng: 35.1, kind: CAMP_LODGE,'
        ' parentPlaceId: "00000000-0000-0000-0000-000000000000"}) { id } }',
        token=token,
    )
    assert "parent place" in body["errors"][0]["message"].lower()


async def test_child_ratings_never_roll_up_into_the_parent(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    risky_camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=mara)
    await create_place(client, token, kind="CAMP_LODGE", parent_place_id=mara)  # nobody has rated it
    for _ in range(3):
        await review(client, await sign_up(client), risky_camp, safety=1)

    d = await data(
        client,
        f'{{ place(placeId: "{mara}") {{ safetyLabel totalReviews'
        f" childSafetySummary {{ safe caution avoid unrated }} }} }}",
    )
    assert d["place"] == {
        "safetyLabel": "UNRATED",
        "totalReviews": 0,
        "childSafetySummary": {"safe": 0, "caution": 0, "avoid": 1, "unrated": 1},
    }


async def _move(client: httpx.AsyncClient, token: str, place_id: str, parent_id: str | None) -> dict:
    parent = f'"{parent_id}"' if parent_id else "null"
    return await gql(
        client,
        f'mutation {{ setParentPlace(placeId: "{place_id}", parentPlaceId: {parent}) {{ parentPlace {{ id }} }} }}',
        token=token,
    )


async def test_the_discoverer_can_move_a_place_into_or_out_of_a_parent(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    mara = await create_place(client, discoverer, kind="PARK_RESERVE")
    camp = await create_place(client, discoverer, kind="CAMP_LODGE")

    body = await _move(client, discoverer, camp, mara)
    assert body["data"]["setParentPlace"]["parentPlace"]["id"] == mara

    body = await _move(client, discoverer, camp, None)
    assert body["data"]["setParentPlace"]["parentPlace"] is None


async def test_only_the_discoverer_can_move_a_place(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    mara = await create_place(client, discoverer, kind="PARK_RESERVE")
    camp = await create_place(client, discoverer, kind="CAMP_LODGE")

    body = await _move(client, await sign_up(client), camp, mara)
    assert "discoverer" in body["errors"][0]["message"].lower()


async def test_a_place_cannot_end_up_inside_itself(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    triangle = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=mara)
    camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=triangle)

    for parent in (mara, camp):  # itself, or one of its own descendants
        body = await _move(client, token, mara, parent)
        assert "inside itself" in body["errors"][0]["message"].lower()
