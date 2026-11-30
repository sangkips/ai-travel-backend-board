"""Helpers for driving the GraphQL API in tests."""

import uuid

import httpx


async def gql(client: httpx.AsyncClient, query: str, token: str | None = None) -> dict:
    """POST a GraphQL operation and return the raw JSON body."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    resp = await client.post("/graphql", json={"query": query}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def data(client: httpx.AsyncClient, query: str, token: str | None = None) -> dict:
    """Run an operation expected to succeed; assert no GraphQL errors."""
    body = await gql(client, query, token)
    assert not body.get("errors"), body.get("errors")
    return body["data"]


async def sign_up(client: httpx.AsyncClient, role: str = "TOURIST") -> str:
    """Register a fresh user and return their access token."""
    tag = uuid.uuid4().hex[:10]
    d = await data(
        client,
        f'mutation {{ signUp(data: {{name: "User {tag}", email: "u_{tag}@example.com",'
        f' role: {role}, password: "supersecret"}}) {{ accessToken }} }}',
    )
    return d["signUp"]["accessToken"]


async def create_place(client: httpx.AsyncClient, token: str) -> str:
    """Add a uniquely-named place and return its id."""
    tag = uuid.uuid4().hex[:10]
    d = await data(
        client,
        f'mutation {{ createPlace(data: {{name: "Place {tag}", lat: -1.5, lng: 35.1}}) {{ id }} }}',
        token=token,
    )
    return d["createPlace"]["id"]


async def review(
    client: httpx.AsyncClient,
    token: str,
    place_id: str,
    safety: int,
    visited_on: str | None = None,
) -> None:
    """Submit a review with the given Safety rating (and optional visit date)."""
    visited = f', visitedOn: "{visited_on}"' if visited_on else ""
    await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: {safety},'
        f" tourismType: NATURE{visited}}}) {{ id }} }}",
        token=token,
    )


async def place_safety(client: httpx.AsyncClient, place_id: str) -> dict:
    """Return the place's safety label and average safety score."""
    d = await data(
        client,
        f'{{ place(placeId: "{place_id}") {{ safetyLabel averageSafetyScore }} }}',
    )
    return d["place"]
