"""Place Kind and Parent Place rules, driven through the GraphQL API (see GLOSSARY.md)."""

import asyncio

import httpx

from tests.gql import create_place, data, gql, review, sign_up, sign_up_moderator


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


async def test_a_moderator_can_move_any_place(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    mara = await create_place(client, discoverer, kind="PARK_RESERVE")
    camp = await create_place(client, discoverer, kind="CAMP_LODGE")

    body = await _move(client, await sign_up_moderator(client), camp, mara)

    assert body["data"]["setParentPlace"]["parentPlace"]["id"] == mara


async def test_only_the_discoverer_or_a_moderator_can_move_a_place(client: httpx.AsyncClient):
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


async def test_a_place_can_be_fetched_with_its_parent_and_children_together(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    triangle = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=mara)
    camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=triangle)

    d = await data(
        client,
        f'{{ place(placeId: "{triangle}") {{ parentPlace {{ id childPlaces {{ id }} }}'
        f" childPlaces {{ id parentPlace {{ id }} }} childSafetySummary {{ unrated }} }} }}",
    )
    assert d["place"] == {
        "parentPlace": {"id": mara, "childPlaces": [{"id": triangle}]},
        "childPlaces": [{"id": camp, "parentPlace": {"id": triangle}}],
        "childSafetySummary": {"unrated": 1},
    }


async def test_the_discoverer_sees_their_own_parent_and_child_places_as_discovered(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    mara = await create_place(client, discoverer, kind="PARK_RESERVE")
    triangle = await create_place(client, discoverer, kind="PARK_RESERVE", parent_place_id=mara)
    await create_place(client, discoverer, kind="CAMP_LODGE", parent_place_id=triangle)

    d = await data(
        client,
        f'{{ place(placeId: "{triangle}") {{ parentPlace {{ isDiscoveredByMe }}'
        f" childPlaces {{ isDiscoveredByMe }} }} }}",
        token=discoverer,
    )
    assert d["place"] == {"parentPlace": {"isDiscoveredByMe": True}, "childPlaces": [{"isDiscoveredByMe": True}]}


async def test_two_places_cannot_be_moved_inside_each_other_at_once(client: httpx.AsyncClient):
    token = await sign_up(client)
    for _ in range(5):  # the race is timing-dependent, so give it several chances to show
        a = await create_place(client, token, kind="PARK_RESERVE")
        b = await create_place(client, token, kind="PARK_RESERVE")

        first, second = await asyncio.gather(_move(client, token, a, b), _move(client, token, b, a))

        rejected = [body for body in (first, second) if body.get("errors")]
        assert len(rejected) == 1
        assert "inside itself" in rejected[0]["errors"][0]["message"].lower()


async def test_absurdly_deep_queries_are_refused(client: httpx.AsyncClient):
    token = await sign_up(client)
    place_id = await create_place(client, token)
    nested = "id"
    for _ in range(15):
        nested = f"childPlaces {{ {nested} }}"

    body = await gql(client, f'{{ place(placeId: "{place_id}") {{ {nested} }} }}')
    assert "depth" in body["errors"][0]["message"].lower()


async def test_nested_places_reflect_earlier_moves_in_the_same_request(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    first_camp = await create_place(client, token, kind="CAMP_LODGE")
    second_camp = await create_place(client, token, kind="CAMP_LODGE")

    d = await data(
        client,
        f'mutation {{ first: setParentPlace(placeId: "{first_camp}", parentPlaceId: "{mara}")'
        f" {{ parentPlace {{ childPlaces {{ id }} }} }}"
        f' second: setParentPlace(placeId: "{second_camp}", parentPlaceId: "{mara}")'
        f" {{ parentPlace {{ childPlaces {{ id }} }} }} }}",
        token=token,
    )
    assert {c["id"] for c in d["second"]["parentPlace"]["childPlaces"]} == {first_camp, second_camp}


async def test_many_simultaneous_nested_requests_all_succeed(client: httpx.AsyncClient):
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE")
    camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=mara)
    query = f'{{ place(placeId: "{camp}") {{ parentPlace {{ id }} childPlaces {{ id }} }} }}'

    bodies = await asyncio.gather(*(gql(client, query) for _ in range(40)))

    assert all(not b.get("errors") and b["data"]["place"]["parentPlace"]["id"] == mara for b in bodies)


async def test_unrated_places_are_not_found_by_a_minimum_safety_search(client: httpx.AsyncClient):
    token = await sign_up(client)
    lonely_five_star = await create_place(client, token)
    await review(client, await sign_up(client), lonely_five_star, safety=5)

    d = await data(client, "{ nearbyPlaces(lat: -1.5, lng: 35.1, radiusKm: 1, minSafetyScore: 4, limit: 100) { id } }")
    assert lonely_five_star not in {p["id"] for p in d["nearbyPlaces"]}


async def test_adding_a_second_place_with_the_same_name_says_so_without_exposing_internals(client: httpx.AsyncClient):
    token = await sign_up(client)
    add_buffalo_camp = (
        'mutation { createPlace(data: {name: "Buffalo Camp", lat: -1.5, lng: 35.1, kind: CAMP_LODGE}) { id } }'
    )
    first = (await data(client, add_buffalo_camp, token=token))["createPlace"]["id"]

    body = await gql(client, add_buffalo_camp, token=token)

    [error] = body["errors"]
    assert error["message"] == 'You\'ve already added a Place called "Buffalo Camp"'
    assert first not in str(body)


async def test_another_user_may_add_a_place_with_a_name_someone_else_used(client: httpx.AsyncClient):
    # Regression guard: names are unique per Discoverer only; Possible Duplicates handle the rest.
    add_buffalo_camp = (
        'mutation { createPlace(data: {name: "Buffalo Camp", lat: -1.5, lng: 35.1, kind: CAMP_LODGE}) { id } }'
    )
    await gql(client, add_buffalo_camp, token=await sign_up(client))

    d = await data(client, add_buffalo_camp, token=await sign_up(client))

    assert d["createPlace"]["id"]


async def test_a_name_differing_only_in_case_or_spaces_is_the_same_name(client: httpx.AsyncClient):
    token = await sign_up(client)
    await create_place(client, token, name="Buffalo Camp")

    body = await gql(
        client,
        'mutation { createPlace(data: {name: " buffalo   CAMP ", lat: -1.5, lng: 35.1, kind: CAMP_LODGE}) { id } }',
        token=token,
    )

    assert body["errors"][0]["message"] == 'You\'ve already added a Place called "buffalo CAMP"'


async def test_place_names_are_stored_without_stray_spaces(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): cleaning the name came with cycle 1.
    d = await data(
        client,
        'mutation { createPlace(data: {name: "  Mara   Serena  Lodge ", lat: -1.5, lng: 35.1, kind: HOTEL}) { name } }',
        token=await sign_up(client),
    )

    assert d["createPlace"]["name"] == "Mara Serena Lodge"


async def test_a_place_needs_a_name_that_is_not_just_spaces(client: httpx.AsyncClient):
    body = await gql(
        client,
        'mutation { createPlace(data: {name: "   ", lat: -1.5, lng: 35.1, kind: HOTEL}) { id } }',
        token=await sign_up(client),
    )

    assert body["errors"][0]["message"] == "A Place needs a name"


async def test_my_places_lists_the_newest_ones_up_to_a_limit(client: httpx.AsyncClient):
    token = await sign_up(client)
    oldest, middle, newest = [await create_place(client, token) for _ in range(3)]

    d = await data(client, "{ myPlaces(limit: 2) { id } }", token=token)

    assert [p["id"] for p in d["myPlaces"]] == [newest, middle]
    assert oldest not in str(d)


async def test_my_places_refuses_a_limit_outside_one_to_fifty(client: httpx.AsyncClient):
    token = await sign_up(client)

    for limit in (0, 51):
        body = await gql(client, f"{{ myPlaces(limit: {limit}) {{ id }} }}", token=token)

        assert body["errors"][0]["message"] == "limit must be between 1 and 50"
