"""Cover Photos: automatic from votes, unless a Moderator chooses one (see GLOSSARY.md: Cover Photo)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, gql, review, sign_up, sign_up_moderator
from tests.photos import jpeg_with_location, upload_photo
from tests.test_photo_reports import report_photo


async def photo_on_new_review(client: httpx.AsyncClient, place_id: str) -> str:
    """An Approved Photo on a fresh Review of ``place_id``; returns its id."""
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    assert photo["moderationStatus"] == "APPROVED"
    return photo["id"]


async def cover_of(client: httpx.AsyncClient, place_id: str) -> str | None:
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ coverPhoto {{ id }} }} }}')
    return (d["place"]["coverPhoto"] or {}).get("id")


async def set_cover(client: httpx.AsyncClient, token: str, place_id: str, photo_id: str | None) -> dict:
    photo = f'"{photo_id}"' if photo_id else "null"
    return await gql(
        client, f'mutation {{ setCoverPhoto(placeId: "{place_id}", photoId: {photo}) {{ id }} }}', token=token
    )


async def test_a_moderator_can_choose_a_places_cover_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    chosen = await photo_on_new_review(client, place_id)
    automatic = await photo_on_new_review(client, place_id)  # newer, so the automatic rule prefers it
    assert await cover_of(client, place_id) == automatic

    assert not (await set_cover(client, await sign_up_moderator(client), place_id, chosen)).get("errors")

    assert await cover_of(client, place_id) == chosen


async def test_a_chosen_cover_that_is_hidden_falls_back_to_the_automatic_one(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Regression guard (mutation-verified): the chosen Cover must still be visible.
    place_id = await create_place(client, await sign_up(client))
    chosen = await photo_on_new_review(client, place_id)
    automatic = await photo_on_new_review(client, place_id)
    await set_cover(client, await sign_up_moderator(client), place_id, chosen)

    for _ in range(3):
        await report_photo(client, await sign_up(client), chosen)

    assert await cover_of(client, place_id) == automatic


async def test_the_cover_must_be_a_photo_of_that_place(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    # Regression guard (mutation-verified).
    place_id = await create_place(client, await sign_up(client))
    elsewhere = await photo_on_new_review(client, await create_place(client, await sign_up(client)))

    body = await set_cover(client, await sign_up_moderator(client), place_id, elsewhere)

    assert body["errors"][0]["message"] == f"Photo {elsewhere} isn't a Photo of this Place"
    assert await cover_of(client, place_id) is None


async def test_only_moderators_choose_cover_photos(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    # Regression guard (mutation-verified): the shared Moderator check.
    place_id = await create_place(client, await sign_up(client))
    photo_id = await photo_on_new_review(client, place_id)

    body = await set_cover(client, await sign_up(client), place_id, photo_id)

    assert body["errors"][0]["message"] == "Only Moderators can do that"
