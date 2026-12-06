"""Boundaries: a large Place's outline, set by Moderators, used to suggest Parent Places (see GLOSSARY.md)."""

import httpx
import pytest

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


async def boundary_of(client: httpx.AsyncClient, place_id: str) -> list[tuple[float, float]] | None:
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ boundary {{ lat lng }} }} }}')
    points = d["place"]["boundary"]
    return None if points is None else [(p["lat"], p["lng"]) for p in points]


async def test_a_place_shows_its_boundary_corners_in_order(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    assert await boundary_of(client, reserve) is None

    await set_boundary(client, await sign_up_moderator(client), reserve, square(lat, lng, 0.2))

    # The corners as given (the API closes the outline itself, so the first isn't repeated at the end).
    expected = [(lat - 0.2, lng - 0.2), (lat - 0.2, lng + 0.2), (lat + 0.2, lng + 0.2), (lat + 0.2, lng - 0.2)]
    corners = await boundary_of(client, reserve)
    assert corners is not None
    assert len(corners) == 4
    assert [c for corner in corners for c in corner] == pytest.approx([c for corner in expected for c in corner])


async def test_set_boundary_answers_with_the_new_outline_and_removing_it_answers_null(client: httpx.AsyncClient):
    # Regression guard: the boundary field reads the stored outline after the mutation (loaders don't cache).
    lat, lng = empty_spot()
    moderator = await sign_up_moderator(client)
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    triangle = f"[{{lat: {lat}, lng: {lng}}}, {{lat: {lat + 0.1}, lng: {lng}}}, {{lat: {lat}, lng: {lng + 0.1}}}]"

    def ask(points: str) -> str:
        return f'mutation {{ setBoundary(placeId: "{reserve}", points: {points}) {{ boundary {{ lat }} }} }}'

    await data(client, ask(square(lat, lng, 0.2)), token=moderator)
    answer = await data(client, ask(triangle), token=moderator)
    assert len(answer["setBoundary"]["boundary"]) == 3

    answer = await data(client, ask("null"), token=moderator)
    assert answer["setBoundary"]["boundary"] is None
    assert await boundary_of(client, reserve) is None


async def test_boundaries_of_many_places_load_in_one_query(client: httpx.AsyncClient, statements: list[str]):
    # Regression guard (no N+1): the boundary field batches through a per-request DataLoader.
    lat, lng = empty_spot()
    token, moderator = await sign_up(client), await sign_up_moderator(client)
    mara = await create_place(client, token, kind="PARK_RESERVE", lat=lat, lng=lng)
    for n in range(3):
        child = await create_place(client, token, kind="PARK_RESERVE", parent_place_id=mara, lat=lat, lng=lng + n / 100)
        await set_boundary(client, moderator, child, square(lat, lng + n / 100, 0.005))
    statements.clear()

    d = await data(client, f'{{ place(placeId: "{mara}") {{ childPlaces {{ boundary {{ lat }} }} }} }}')

    assert [len(c["boundary"]) for c in d["place"]["childPlaces"]] == [4, 4, 4]
    assert len([s for s in statements if "places.boundary IS NOT NULL" in s]) == 1  # the Boundary lookup


async def test_a_corner_given_twice_in_a_row_is_kept_once(client: httpx.AsyncClient):
    lat, lng = empty_spot()
    reserve = await create_place(client, await sign_up(client), kind="PARK_RESERVE", lat=lat, lng=lng)
    corner = f"{{lat: {lat}, lng: {lng}}}"
    doubled = f"[{corner}, {corner}, {{lat: {lat + 0.1}, lng: {lng}}}, {{lat: {lat}, lng: {lng + 0.1}}}]"

    await set_boundary(client, await sign_up_moderator(client), reserve, doubled)

    corners = await boundary_of(client, reserve)
    assert corners is not None
    assert len(corners) == 3
