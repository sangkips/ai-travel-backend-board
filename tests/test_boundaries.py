"""Boundaries: a large Place's outline, set by Moderators, used to suggest Parent Places (see GLOSSARY.md)."""

import httpx

from tests.gql import create_place, data, gql, sign_up, sign_up_moderator
from tests.test_search import empty_spot


def square(lat: float, lng: float, half_side: float) -> str:
    """A square Boundary centred on (lat, lng), as GraphQL points."""
    corners = [(-1, -1), (-1, 1), (1, 1), (1, -1)]
    points = ", ".join(f"{{lat: {lat + a * half_side}, lng: {lng + b * half_side}}}" for a, b in corners)
    return f"[{points}]"


async def set_boundary(client: httpx.AsyncClient, token: str, place_id: str, points: str) -> dict:
    """Set (or with points "null", remove) a Place's Boundary; returns the raw GraphQL body."""
    return await gql(
        client, f'mutation {{ setBoundary(placeId: "{place_id}", points: {points}) {{ id }} }}', token=token
    )


async def suggested_parents(client: httpx.AsyncClient, lat: float, lng: float) -> list[str]:
    d = await data(client, f"{{ suggestedParentPlaces(lat: {lat}, lng: {lng}) {{ id }} }}")
    return [p["id"] for p in d["suggestedParentPlaces"]]


async def test_a_place_dropped_inside_a_boundary_is_suggested_that_parent(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    assert not (await set_boundary(client, await sign_up_moderator(client), reserve, square(lat, lng, 0.2))).get(
        "errors"
    )

    assert await suggested_parents(client, lat + 0.1, lng - 0.1) == [reserve]
    assert await suggested_parents(client, lat + 0.3, lng) == []  # outside it


async def test_nested_boundaries_suggest_the_innermost_place_first(client: httpx.AsyncClient):
    # Regression guard: ordering by area comes with cycle 1's query; mutation-verified below.
    lat, lng = empty_spot()
    token, moderator = await sign_up(client), await sign_up_moderator(client)
    mara = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    triangle = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=mara, lat=lat, lng=lng)
    await set_boundary(client, moderator, triangle, square(lat, lng, 0.1))  # set first, so id order can't help
    await set_boundary(client, moderator, mara, square(lat, lng, 0.4))

    assert await suggested_parents(client, lat, lng) == [triangle, mara]


async def test_only_moderators_set_boundaries(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): the Moderator check is shared with the Moderator Queue.
    lat, lng = empty_spot()
    discoverer = await sign_up(client)
    reserve = await create_place(client, discoverer, kind="PARK_RESERVE", lat=lat, lng=lng)

    body = await set_boundary(client, discoverer, reserve, square(lat, lng, 0.2))

    assert body["errors"][0]["message"] == "Only Moderators can do that"
    assert await suggested_parents(client, lat, lng) == []


async def test_a_boundary_must_be_a_real_area(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    moderator = await sign_up_moderator(client)
    two_points = f"[{{lat: {lat}, lng: {lng}}}, {{lat: {lat + 0.1}, lng: {lng}}}]"
    bow_tie = (
        f"[{{lat: {lat}, lng: {lng}}}, {{lat: {lat + 0.1}, lng: {lng + 0.1}}},"
        f" {{lat: {lat}, lng: {lng + 0.1}}}, {{lat: {lat + 0.1}, lng: {lng}}}]"
    )

    replies = [await set_boundary(client, moderator, reserve, points) for points in (two_points, bow_tie)]

    assert [r["errors"][0]["message"] for r in replies] == [
        "A Boundary needs at least 3 points, and its edges must not cross"
    ] * 2


async def test_a_removed_boundary_suggests_nothing(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): null clears the Boundary.
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    moderator = await sign_up_moderator(client)
    await set_boundary(client, moderator, reserve, square(lat, lng, 0.2))

    assert not (await set_boundary(client, moderator, reserve, "null")).get("errors")

    assert await suggested_parents(client, lat, lng) == []


async def test_boundary_points_must_be_on_the_globe(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    off_the_globe = "[{lat: 95, lng: 0}, {lat: 95, lng: 1}, {lat: 96, lng: 1}]"

    body = await set_boundary(client, await sign_up_moderator(client), reserve, off_the_globe)

    assert (
        body["errors"][0]["message"]
        == "Boundary points need a latitude from -90 to 90 and a longitude from -180 to 180"
    )
