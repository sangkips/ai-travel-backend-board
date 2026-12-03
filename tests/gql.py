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


async def sign_up_moderator(client: httpx.AsyncClient) -> str:
    """Register a fresh user, make them a Moderator with the operator command, and return their token."""
    from src.commands.moderators import grant_moderator  # imports settings/DB, so only when needed

    tag = uuid.uuid4().hex[:10]
    email = f"mod_{tag}@example.com"
    d = await data(
        client,
        f'mutation {{ signUp(data: {{name: "Moderator {tag}", email: "{email}",'
        ' role: TOURIST, password: "supersecret"}) { accessToken } }',
    )
    await grant_moderator(email)
    return d["signUp"]["accessToken"]


async def create_place(
    client: httpx.AsyncClient,
    token: str,
    kind: str = "ATTRACTION",
    parent_place_id: str | None = None,
    name: str | None = None,
    lat: float = -1.5,
    lng: float = 35.1,
) -> str:
    """Add a place (uniquely named unless ``name`` is given) and return its id."""
    name = name or f"Place {uuid.uuid4().hex[:10]}"
    parent = f', parentPlaceId: "{parent_place_id}"' if parent_place_id else ""
    d = await data(
        client,
        f'mutation {{ createPlace(data: {{name: "{name}", lat: {lat}, lng: {lng}, kind: {kind}{parent}}}) {{ id }} }}',
        token=token,
    )
    return d["createPlace"]["id"]


async def review(
    client: httpx.AsyncClient,
    token: str,
    place_id: str,
    safety: int,
    visited_on: str | None = None,
    **aspect_ratings: int,
) -> str:
    """Submit a review with a Safety rating, optional visit date, and other Aspect Ratings; return its id.

    Aspect Ratings are passed by GraphQL field name, e.g. ``foodRating=4``.
    """
    visited = f', visitedOn: "{visited_on}"' if visited_on else ""
    others = "".join(f", {field}: {value}" for field, value in aspect_ratings.items())
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: {safety},'
        f" tourismType: NATURE{visited}{others}}}) {{ id }} }}",
        token=token,
    )
    return d["createReview"]["id"]


async def place_safety(client: httpx.AsyncClient, place_id: str) -> dict:
    """Return the place's safety label and average safety score."""
    d = await data(
        client,
        f'{{ place(placeId: "{place_id}") {{ safetyLabel averageSafetyScore }} }}',
    )
    return d["place"]


async def place_aspect(client: httpx.AsyncClient, place_id: str, aspect: str) -> dict:
    """Return ``{"average": ..., "ratingCount": ...}`` for one Aspect of a place."""
    d = await data(
        client,
        f'{{ place(placeId: "{place_id}") {{ aspects {{ aspect average ratingCount }} }} }}',
    )
    found = next(a for a in d["place"]["aspects"] if a["aspect"] == aspect)
    return {"average": found["average"], "ratingCount": found["ratingCount"]}
