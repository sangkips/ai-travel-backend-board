"""Cancelling a Photo upload that failed: only an unconfirmed one goes, so the 10-Photo limit holds."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, gql, review, sign_up
from tests.photos import jpeg_with_location, upload_photo


async def _request_upload(client: httpx.AsyncClient, token: str, review_id: str) -> dict:
    return await gql(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg") {{ photoId }} }}',
        token=token,
    )


async def _cancel(client: httpx.AsyncClient, token: str, photo_id: str) -> dict:
    return await gql(client, f'mutation {{ cancelPhotoUpload(photoId: "{photo_id}") }}', token=token)


async def test_cancelling_an_unconfirmed_upload_frees_its_place_among_the_ten(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo_ids = [
        (await _request_upload(client, author, review_id))["data"]["requestPhotoUpload"]["photoId"] for _ in range(10)
    ]

    cancelled = await _cancel(client, author, photo_ids[0])  # its PUT to storage failed

    assert cancelled["data"] == {"cancelPhotoUpload": True}
    assert "errors" not in await _request_upload(client, author, review_id)
    d = await data(client, "{ myReviews { photos { id } } }", token=author)
    assert photo_ids[0] not in {p["id"] for p in d["myReviews"][0]["photos"]}


async def test_a_confirmed_photo_cannot_be_cancelled(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    cancelled = await _cancel(client, author, photo["id"])

    assert cancelled["data"] == {"cancelPhotoUpload": False}
    d = await data(client, "{ myReviews { photos { id } } }", token=author)
    assert photo["id"] in {p["id"] for p in d["myReviews"][0]["photos"]}


async def test_only_the_photos_author_can_cancel_its_upload(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author, someone_else = await sign_up(client), await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo_id = (await _request_upload(client, author, review_id))["data"]["requestPhotoUpload"]["photoId"]

    body = await _cancel(client, someone_else, photo_id)

    assert body["errors"][0]["message"] == "Only the Photo's author can cancel its upload"
    d = await data(client, "{ myReviews { photos { id } } }", token=author)
    assert photo_id in {p["id"] for p in d["myReviews"][0]["photos"]}


async def test_a_cancel_succeeds_even_if_storage_cannot_delete_the_upload_yet(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    # The Photo is gone once cancelled; a leftover upload is the incoming bucket's lifecycle rule's job.
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo_id = (await _request_upload(client, author, review_id))["data"]["requestPhotoUpload"]["photoId"]

    async def storage_down(*args, **kwargs):
        raise ConnectionError("storage unreachable")

    monkeypatch.setattr(PhotoStorageRepository, "delete_uploads", storage_down)
    cancelled = await _cancel(client, author, photo_id)

    assert cancelled == {"data": {"cancelPhotoUpload": True}}


async def test_a_confirm_racing_a_cancel_says_the_photo_is_gone(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    # The cancel lands while confirm checks an empty upload: confirm must not fail on the missing row.
    from sqlalchemy import delete

    from src.database import AsyncSessionLocal
    from src.models.photos import Photo
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo_id = (await _request_upload(client, author, review_id))["data"]["requestPhotoUpload"]["photoId"]

    async def empty_upload_cancelled_meanwhile(self, checked_id):
        async with AsyncSessionLocal() as other_request:  # the concurrent cancelPhotoUpload
            await other_request.execute(delete(Photo).where(Photo.id == checked_id))
            await other_request.commit()
        return 0

    monkeypatch.setattr(PhotoStorageRepository, "upload_size", empty_upload_cancelled_meanwhile)
    body = await gql(client, f'mutation {{ confirmPhotoUpload(photoId: "{photo_id}") {{ id }} }}', token=author)

    assert body["errors"][0]["message"] == f"Photo {photo_id} not found"
