"""Searching for Places: nearbyPlaces filters (see GLOSSARY.md: Aspect, Place Kind, Parent Place)."""

import random

import httpx

from tests.gql import create_place, data, review, sign_up


def empty_spot() -> tuple[float, float]:
    """A random point far from other tests' Places, so each search sees only its own."""
    return round(random.uniform(-60, 60), 5), round(random.uniform(-170, 170), 5)


async def nearby(client: httpx.AsyncClient, lat: float, lng: float, filters: str = "") -> set[str]:
    """Ids of Places within 1 km of (lat, lng) that match ``filters`` (GraphQL arguments)."""
    d = await data(client, f"{{ nearbyPlaces(lat: {lat}, lng: {lng}, radiusKm: 1, limit: 100{filters}) {{ id }} }}")
    return {p["id"] for p in d["nearbyPlaces"]}


async def rated(client: httpx.AsyncClient, place_id: str, times: int = 3, safety: int = 3, **aspect_ratings: int):
    """Give ``place_id`` ``times`` Reviews from different users, each with the same ratings."""
    for _ in range(times):
        await review(client, await sign_up(client), place_id, safety, None, **aspect_ratings)


async def test_aspect_minimums_find_only_places_rated_at_least_that_high(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    great_food = await create_place(client, token, lat=lat, lng=lng)
    poor_food = await create_place(client, token, lat=lat, lng=lng)
    await rated(client, great_food, foodRating=5)
    await rated(client, poor_food, foodRating=2)

    found = await nearby(client, lat, lng, ", aspectMinimums: [{aspect: FOOD, min: 4}]")

    assert found == {great_food}


async def test_places_unrated_on_an_aspect_never_match_its_minimum(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    two_raters = await create_place(client, token, lat=lat, lng=lng)
    await rated(client, two_raters, times=2, foodRating=5)

    assert await nearby(client, lat, lng, ", aspectMinimums: [{aspect: FOOD, min: 4}]") == set()


async def test_kinds_find_only_places_of_those_kinds(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    camp = await create_place(client, token, kind="CAMP_LODGE", lat=lat, lng=lng)
    hotel = await create_place(client, token, kind="HOTEL", lat=lat, lng=lng)
    await create_place(client, token, kind="BEACH", lat=lat, lng=lng)

    assert await nearby(client, lat, lng, ", kinds: [CAMP_LODGE, HOTEL]") == {camp, hotel}


async def test_searching_inside_a_place_finds_everything_nested_in_it_at_any_depth(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat, lng=lng)
    viewpoint = await create_place(client, token, kind="VIEWPOINT", parent_place_id=camp, lat=lat, lng=lng)
    await create_place(client, token, lat=lat, lng=lng)  # nearby, but not inside the reserve

    assert await nearby(client, lat, lng, f', insidePlaceId: "{reserve}"') == {camp, viewpoint}


async def test_searching_inside_a_place_looks_beyond_the_radius_when_nothing_is_within_it(
    client: httpx.AsyncClient,
):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    far_camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat + 0.27, lng=lng)

    assert await nearby(client, lat, lng, f', insidePlaceId: "{reserve}"') == {far_camp}  # ~30 km, radius 1 km


async def test_searching_inside_a_place_keeps_to_the_radius_when_something_is_within_it(
    client: httpx.AsyncClient,
):
    # Regression guard (mutation-verified): the fallback is only for when nothing is within the radius.
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    near_camp = await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat, lng=lng)
    await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat + 0.27, lng=lng)

    assert await nearby(client, lat, lng, f', insidePlaceId: "{reserve}"') == {near_camp}


async def test_a_later_empty_page_inside_a_place_does_not_switch_to_the_fallback(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): page 2 being empty means the radius results ran out.
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat, lng=lng)
    await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat + 0.27, lng=lng)

    d = await data(
        client,
        f'{{ nearbyPlaces(lat: {lat}, lng: {lng}, radiusKm: 1, insidePlaceId: "{reserve}", limit: 1, offset: 1)'
        " { id } }",
    )

    assert d["nearbyPlaces"] == []


async def test_a_zero_radius_inside_a_place_finds_nothing(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    token = await sign_up(client)
    reserve = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    await create_place(client, token, kind="CAMP_LODGE", parent_place_id=reserve, lat=lat + 0.27, lng=lng)

    d = await data(
        client, f'{{ nearbyPlaces(lat: {lat}, lng: {lng}, radiusKm: 0, insidePlaceId: "{reserve}") {{ id }} }}'
    )

    assert d["nearbyPlaces"] == []
