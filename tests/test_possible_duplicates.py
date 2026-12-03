"""Possible Duplicates: offered before a user adds a Place that may already exist (see GLOSSARY.md)."""

import httpx

from tests.gql import create_place, data, sign_up
from tests.test_search import empty_spot

# Roughly 50 m / 500 m north, in degrees of latitude.
FIFTY_METRES = 0.00045
FIVE_HUNDRED_METRES = 0.0045


async def possible_duplicates(
    client: httpx.AsyncClient, name: str, lat: float, lng: float, parent_place_id: str | None = None
) -> set[str]:
    """Ids of the Places offered as Possible Duplicates of a new Place."""
    parent = f', parentPlaceId: "{parent_place_id}"' if parent_place_id else ""
    d = await data(client, f'{{ possibleDuplicates(name: "{name}", lat: {lat}, lng: {lng}{parent}) {{ id }} }}')
    return {p["id"] for p in d["possibleDuplicates"]}


async def test_a_similarly_named_place_nearby_is_a_possible_duplicate(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    buffalo = await create_place(client, token, name="Buffalo Camp", lat=lat, lng=lng)
    await create_place(client, token, name="Sunset Market", lat=lat, lng=lng)

    assert await possible_duplicates(client, "Buffalo Camp Mara", lat + FIFTY_METRES, lng) == {buffalo}


async def test_a_similarly_named_place_under_the_same_parent_is_a_possible_duplicate_at_any_distance(
    client: httpx.AsyncClient,
):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    inside = await create_place(client, token, name="Buffalo Camp", parent_place_id=reserve, lat=lat, lng=lng)
    elsewhere = await sign_up(client)
    await create_place(client, elsewhere, name="Buffalo Camp", lat=lat, lng=lng)  # 500 m off, not in the reserve

    found = await possible_duplicates(client, "Buffalo Camp", lat + FIVE_HUNDRED_METRES, lng, parent_place_id=reserve)

    assert found == {inside}


async def test_the_parent_place_being_added_into_is_never_its_possible_duplicate(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, name="Mara Reserve", kind="PARK_RESERVE", lat=lat, lng=lng)

    assert await possible_duplicates(client, "Mara Reserve Camp", lat, lng, parent_place_id=reserve) == set()


async def test_a_similarly_named_place_nested_deeper_under_the_parent_is_a_possible_duplicate(
    client: httpx.AsyncClient,
):
    lat, lng = empty_spot()
    token = await sign_up(client)
    mara = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    triangle = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=mara, lat=lat, lng=lng)
    deeper = await create_place(client, token, name="Buffalo Camp", parent_place_id=triangle, lat=lat, lng=lng)

    found = await possible_duplicates(client, "Buffalo Camp", lat + FIVE_HUNDRED_METRES, lng, parent_place_id=mara)

    assert found == {deeper}


async def test_no_place_the_new_one_sits_inside_is_its_possible_duplicate(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, name="Mara Reserve", kind="PARK_RESERVE", lat=lat, lng=lng)
    triangle = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=reserve, lat=lat, lng=lng)

    assert await possible_duplicates(client, "Mara Reserve Camp", lat, lng, parent_place_id=triangle) == set()
