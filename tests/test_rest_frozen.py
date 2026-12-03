"""The REST place/review endpoints are frozen: new features are GraphQL-only (CLAUDE.md)."""

import httpx

from tests.gql import create_place, sign_up

FROZEN_PLACE_FIELDS = {
    "id",
    "name",
    "lat",
    "lng",
    "city",
    "country",
    "average_safety_score",
    "safety_label",
    "total_reviews",
    "dominant_tourism_type",
    "distance_km",
    "created_at",
    "address",
    "created_by_id",
    "last_review_at",
    "is_discovered_by_me",
}


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_rest_place_creation_ignores_graphql_only_fields(client: httpx.AsyncClient):
    token = await sign_up(client)
    parent = await create_place(client, token, kind="PARK_RESERVE")

    resp = await client.post(
        "/api/v1/places",
        json={"name": "Rest camp", "lat": -1.5, "lng": 35.1, "kind": "HOTEL", "parent_place_id": parent},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    assert set(resp.json()) == FROZEN_PLACE_FIELDS


async def test_rest_place_creation_with_an_unknown_parent_still_succeeds(client: httpx.AsyncClient):
    token = await sign_up(client)

    resp = await client.post(
        "/api/v1/places",
        json={
            "name": "Rest lodge",
            "lat": -1.5,
            "lng": 35.1,
            "parent_place_id": "00000000-0000-0000-0000-000000000000",
        },
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text


async def test_rest_reviews_keep_their_frozen_shape(client: httpx.AsyncClient):
    token = await sign_up(client)
    place_id = await create_place(client, token)

    resp = await client.post(
        "/api/v1/reviews",
        json={"place_id": place_id, "safety_score": 4, "tourism_type": "NATURE", "food_rating": 5},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    assert not {k for k in resp.json() if k.endswith("_rating")}

    resp = await client.get(f"/api/v1/places/{place_id}", headers=_auth(token))
    assert set(resp.json()) == FROZEN_PLACE_FIELDS


async def test_rest_lists_only_show_approved_reviews(client: httpx.AsyncClient, checker):
    checker.fail()
    token = await sign_up(client)
    place_id = await create_place(client, token)
    resp = await client.post(
        "/api/v1/reviews",
        json={"place_id": place_id, "safety_score": 4, "tourism_type": "NATURE", "text": "Pending one"},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text

    listed = await client.get("/api/v1/reviews", params={"place_id": place_id}, headers=_auth(token))
    mine = await client.get("/api/v1/reviews/mine", headers=_auth(token))
    assert listed.json() == []
    assert mine.json() == []


async def test_rest_place_creation_answers_bad_names_with_client_errors(client: httpx.AsyncClient):
    token = await sign_up(client)
    await client.post("/api/v1/places", json={"name": "Rest Lodge", "lat": -1.5, "lng": 35.1}, headers=_auth(token))

    blank = await client.post("/api/v1/places", json={"name": "  ", "lat": -1.5, "lng": 35.1}, headers=_auth(token))
    taken = await client.post(
        "/api/v1/places", json={"name": "rest  lodge", "lat": -1.5, "lng": 35.1}, headers=_auth(token)
    )

    assert (blank.status_code, blank.json()) == (400, {"detail": "A Place needs a name"})
    assert (taken.status_code, taken.json()) == (409, {"detail": 'You\'ve already added a Place called "rest lodge"'})
