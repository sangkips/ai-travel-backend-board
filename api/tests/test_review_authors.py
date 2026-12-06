"""A Review is signed with its author's first name and last initial (GLOSSARY.md: Review), loaded per list at once."""

import uuid

import httpx
from sqlalchemy import text

from src.database import AsyncSessionLocal
from src.services.auth_service import decode_token
from tests.gql import create_place, data, gql, review, sign_up


async def sign_up_as(client: httpx.AsyncClient, name: str) -> str:
    """Register a user with the given name; return their token."""
    tag = uuid.uuid4().hex[:10]
    d = await data(
        client,
        f'mutation {{ signUp(data: {{name: "{name}", email: "n_{tag}@example.com",'
        f' role: TOURIST, password: "supersecret"}}) {{ accessToken }} }}',
    )
    return d["signUp"]["accessToken"]


async def test_a_review_is_signed_with_its_author_s_first_name_and_last_initial(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    await review(client, await sign_up_as(client, "Amina Wanjiru Otieno"), place_id, safety=4)  # public at once
    await review(client, await sign_up_as(client, "Brian"), place_id, safety=2)

    reviews = (await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ safetyScore authorName }} }}'))[
        "placeReviews"
    ]

    assert sorted((r["safetyScore"], r["authorName"]) for r in reviews) == [(2, "Brian"), (4, "Amina O.")]


# Regression guard (mutation-verified): a list's author names load together, not one query per Review.
async def test_a_list_of_reviews_loads_its_author_names_in_one_query(client: httpx.AsyncClient, statements: list[str]):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    for safety in (1, 2, 3, 4):
        await review(client, await sign_up(client), place_id, safety=safety)
    statements.clear()

    reviews = (await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ authorName }} }}'))["placeReviews"]

    assert len(reviews) == 4
    assert all(r["authorName"] for r in reviews)
    assert len([s for s in statements if "users.name" in s and "users.id IN" in s]) == 1


# Regression guard (mutation-verified on the resolver's null check): deleting an account clears its Reviews'
# author (ON DELETE SET NULL), and they come back unsigned (null), not an error.
async def test_a_review_whose_author_deleted_their_account_has_no_name(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    author = await sign_up(client)
    await review(client, author, place_id, safety=3)
    # No API deletes an account yet: the operator removes the row (the Review keeps its ratings, ON DELETE SET NULL).
    async with AsyncSessionLocal() as db:
        await db.execute(text("DELETE FROM users WHERE id = :id"), {"id": uuid.UUID(decode_token(author)["sub"])})
        await db.commit()

    body = await gql(client, f'{{ placeReviews(placeId: "{place_id}") {{ safetyScore authorName }} }}')

    assert "errors" not in body, body["errors"]
    assert body["data"]["placeReviews"] == [{"safetyScore": 3, "authorName": None}]
