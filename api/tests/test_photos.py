"""Photos on Reviews, driven through the GraphQL API against S3-compatible storage (see GLOSSARY.md)."""

import asyncio
import os
from datetime import datetime, timedelta

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, gql, review, sign_up
from tests.photos import exif_of, jpeg_with_location, size_of, upload_photo


async def test_an_approved_photo_joins_its_places_gallery_without_its_location(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=5)
    original = jpeg_with_location()
    assert exif_of(original), "the test image should carry EXIF to begin with"

    photo = await upload_photo(client, author, review_id, original)

    assert photo["moderationStatus"] == "APPROVED"
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ photos {{ id url thumbnailUrl }} }} }}')
    [shown] = d["place"]["photos"]
    assert shown["id"] == photo["id"]
    async with httpx.AsyncClient() as anyone:
        full = (await anyone.get(shown["url"])).raise_for_status().content
        thumb = (await anyone.get(shown["thumbnailUrl"])).raise_for_status().content
    assert dict(exif_of(full)) == {}
    assert size_of(full) == (1600, 1200)
    assert max(size_of(thumb)) == 400


async def test_only_the_reviews_author_can_add_photos_to_it(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=4)

    body = await gql(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg") {{ photoId }} }}',
        token=await sign_up(client),
    )

    assert body["errors"][0]["message"] == "Only the Review's author can add Photos to it"


async def test_only_the_photos_author_can_confirm_its_upload(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    d = await data(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg") {{ photoId }} }}',
        token=author,
    )

    body = await gql(
        client,
        f'mutation {{ confirmPhotoUpload(photoId: "{d["requestPhotoUpload"]["photoId"]}") {{ id }} }}',
        token=await sign_up(client),
    )

    assert body["errors"][0]["message"] == "Only the Review's author can add Photos to it"


async def test_photos_must_be_jpeg_png_or_webp(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)

    body = await gql(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/gif") {{ photoId }} }}',
        token=author,
    )

    assert body["errors"][0]["message"] == "Photos must be JPEG, PNG or WebP"


async def _request_upload(client: httpx.AsyncClient, token: str, review_id: str) -> dict:
    return await gql(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg") {{ photoId }} }}',
        token=token,
    )


async def test_a_review_can_have_at_most_ten_photos(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    for _ in range(10):
        assert "errors" not in await _request_upload(client, author, review_id)

    body = await _request_upload(client, author, review_id)

    assert body["errors"][0]["message"] == "A Review can have at most 10 Photos"


async def test_requests_at_the_same_moment_cannot_exceed_ten_photos(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    for _ in range(8):
        await _request_upload(client, author, review_id)

    bodies = await asyncio.gather(*(_request_upload(client, author, review_id) for _ in range(6)))

    assert sum("errors" not in body for body in bodies) == 2


async def _gallery(client: httpx.AsyncClient, place_id: str) -> list[str]:
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ photos {{ id }} }} }}')
    return [p["id"] for p in d["place"]["photos"]]


async def test_a_photo_waits_for_its_review_to_be_approved(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from src.worker import check_review

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    checker.fail()  # the Review's text can't be checked yet, so it stays Pending
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        ' text: "Quiet camp"}) { id } }',
        token=author,
    )
    review_id = d["createReview"]["id"]

    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    assert photo["moderationStatus"] == "APPROVED"
    assert await _gallery(client, place_id) == []

    checker.approve()
    await check_review.kiq(review_id, (datetime.utcnow() + timedelta(hours=1)).isoformat())

    assert await _gallery(client, place_id) == [photo["id"]]


async def test_a_rejected_photo_is_hidden_and_its_author_is_told_why(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    checker.photo_outcome, checker.photo_reason = "REJECTED", "Shows explicit content"

    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    assert await _gallery(client, place_id) == []
    d = await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ id photos {{ id }} }} }}')
    assert d["placeReviews"] == [{"id": review_id, "photos": []}]
    d = await data(client, "{ myReviews { photos { id moderationStatus moderationReason } } }", token=author)
    assert d["myReviews"][0]["photos"] == [
        {"id": photo["id"], "moderationStatus": "REJECTED", "moderationReason": "Shows explicit content"}
    ]


async def test_a_photo_must_be_uploaded_before_it_is_confirmed(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo_id = (await _request_upload(client, author, review_id))["data"]["requestPhotoUpload"]["photoId"]

    body = await gql(client, f'mutation {{ confirmPhotoUpload(photoId: "{photo_id}") {{ id }} }}', token=author)

    assert body["errors"][0]["message"] == "Upload the Photo before confirming it"


async def test_a_photo_over_ten_megabytes_is_rejected_and_discarded(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)

    photo = await upload_photo(client, author, review_id, b"\xff" * (10 * 1024 * 1024 + 1))

    assert photo["moderationStatus"] == "REJECTED"
    assert photo["moderationReason"] == "Photos can be at most 10 MB"
    assert checker.checked_photos == []
    listed = storage.list_objects_v2(Bucket=os.environ["PHOTO_INCOMING_BUCKET"], Prefix=f"incoming/{photo['id']}")
    assert listed.get("KeyCount", 0) == 0


async def test_a_rejected_photo_does_not_use_up_one_of_the_ten(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    rejected = await upload_photo(client, author, review_id, b"not an image")
    assert rejected["moderationStatus"] == "REJECTED"

    bodies = [await _request_upload(client, author, review_id) for _ in range(10)]

    assert [body.get("errors") for body in bodies] == [None] * 10


async def _vote(client: httpx.AsyncClient, review_id: str, up: bool = True) -> None:
    await data(
        client,
        f'mutation {{ voteReview(data: {{reviewId: "{review_id}", isUpvote: {str(up).lower()}}}) {{ id }} }}',
        token=await sign_up(client),
    )


async def _cover(client: httpx.AsyncClient, place_id: str) -> str | None:
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ coverPhoto {{ id }} }} }}')
    return d["place"]["coverPhoto"] and d["place"]["coverPhoto"]["id"]


async def test_the_cover_photo_comes_from_the_most_upvoted_review(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    liked_author, other_author = await sign_up(client), await sign_up(client)
    liked_review = await review(client, liked_author, place_id, safety=5)
    other_review = await review(client, other_author, place_id, safety=4)
    liked = await upload_photo(client, liked_author, liked_review, jpeg_with_location())
    await upload_photo(client, other_author, other_review, jpeg_with_location())  # newer, but less liked
    await _vote(client, liked_review)
    await _vote(client, liked_review)
    await _vote(client, other_review)

    assert await _cover(client, place_id) == liked["id"]


async def test_on_a_tie_the_newest_photo_is_the_cover(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    # Regression guard for the tie-break in the cover query (verified by removing it).
    place_id = await create_place(client, await sign_up(client))
    assert await _cover(client, place_id) is None
    first_author, second_author = await sign_up(client), await sign_up(client)
    first_review = await review(client, first_author, place_id, safety=5)
    second_review = await review(client, second_author, place_id, safety=4)
    await upload_photo(client, first_author, first_review, jpeg_with_location())
    newest = await upload_photo(client, second_author, second_review, jpeg_with_location())

    assert await _cover(client, place_id) == newest["id"]


async def test_galleries_covers_and_review_photos_are_batched(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, statements: list[str]
):
    # Regression guard: no query per Place or per Review (verified with DataLoader batches of one).
    discoverer, author = await sign_up(client), await sign_up(client)
    place_ids = [await create_place(client, discoverer) for _ in range(3)]
    for place_id in place_ids:
        await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    statements.clear()

    d = await data(
        client,
        "{ nearbyPlaces(lat: -1.5, lng: 35.1, limit: 50) { id photos { id } coverPhoto { id } } }",
    )
    assert len(d["nearbyPlaces"]) >= 3
    assert len([s for s in statements if "FROM photos" in s]) == 2  # one gallery query, one cover query

    statements.clear()
    await data(client, "{ myReviews(limit: 50) { photos { id } } }", token=author)
    await data(client, f'{{ placeReviews(placeId: "{place_ids[0]}") {{ photos {{ id }} }} }}')
    assert len([s for s in statements if "FROM photos" in s]) == 2  # one per top-level list


async def test_confirming_an_upload_again_returns_the_photo_as_it_stands(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    d = await data(
        client, f'mutation {{ confirmPhotoUpload(photoId: "{photo["id"]}") {{ moderationStatus }} }}', token=author
    )

    assert d["confirmPhotoUpload"]["moderationStatus"] == "APPROVED"
    assert len(checker.checked_photos) == 1


async def test_a_gallery_shows_the_newest_photos_up_to_a_limit(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    ids = [(await upload_photo(client, author, review_id, jpeg_with_location(160, 120)))["id"] for _ in range(3)]

    d = await data(client, f'{{ place(placeId: "{place_id}") {{ photos(limit: 2) {{ id }} }} }}')

    assert [p["id"] for p in d["place"]["photos"]] == [ids[2], ids[1]]


async def test_a_gallery_page_is_at_most_fifty_photos(client: httpx.AsyncClient, storage):
    place_id = await create_place(client, await sign_up(client))

    body = await gql(client, f'{{ place(placeId: "{place_id}") {{ photos(limit: 51) {{ id }} }} }}')

    assert body["errors"][0]["message"] == "limit must be between 1 and 50"


async def test_photos_cannot_be_added_to_a_rejected_review(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    checker.reject("Contains a phone number")
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        ' text: "Call 0712 345 678"}) { id } }',
        token=author,
    )

    body = await _request_upload(client, author, d["createReview"]["id"])

    assert body["errors"][0]["message"] == "Photos can't be added to a Rejected Review"


async def test_an_empty_upload_is_rejected_when_confirmed(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    # Decided at confirm, without the worker: R2 answers a ranged read of an empty object with
    # 416 InvalidRange, which the worker would retry for 24 hours.
    import src.worker

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)

    async def worker_unavailable(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    monkeypatch.setattr(src.worker.process_photo, "kiq", worker_unavailable)
    photo = await upload_photo(client, author, review_id, b"")

    assert photo["moderationStatus"] == "REJECTED"
    assert photo["moderationReason"] == "Not a readable JPEG, PNG or WebP image"


async def test_the_author_is_notified_when_the_automated_check_rejects_their_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    checker.photo_outcome, checker.photo_reason = "REJECTED", "Explicit content"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)

    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    d = await data(client, "{ notifications { kind photoId reason } }", token=author)
    assert d["notifications"] == [{"kind": "PHOTO_REJECTED", "photoId": photo["id"], "reason": "Explicit content"}]


async def _storage_cannot_move_files(monkeypatch) -> None:
    """Make every move of a Photo's files fail, as during an object storage outage."""
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    async def outage(self, *args, **kwargs):
        raise ConnectionError("object storage unreachable")

    monkeypatch.setattr(PhotoStorageRepository, "move_files", outage)


async def test_an_approved_photo_joins_the_gallery_only_once_its_files_are_public(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.worker import sync_photo_files

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=5)
    with monkeypatch.context() as patch:
        await _storage_cannot_move_files(patch)
        photo = await upload_photo(client, author, review_id, jpeg_with_location())

        assert photo["moderationStatus"] == "APPROVED"
        assert await _gallery(client, place_id) == []  # its files still wait privately: they'd fail to load

    await sync_photo_files()  # the sweeper retries once storage is back

    assert await _gallery(client, place_id) == [photo["id"]]


async def test_a_photo_becomes_the_cover_only_once_its_files_are_public(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.worker import sync_photo_files

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=5)
    cover = f'{{ place(placeId: "{place_id}") {{ coverPhoto {{ id }} }} }}'
    with monkeypatch.context() as patch:
        await _storage_cannot_move_files(patch)
        photo = await upload_photo(client, author, review_id, jpeg_with_location())

        assert (await data(client, cover))["place"]["coverPhoto"] is None

    await sync_photo_files()

    assert (await data(client, cover))["place"]["coverPhoto"] == {"id": photo["id"]}


async def test_the_author_sees_whether_a_photo_is_published_yet(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.worker import sync_photo_files

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=5)

    async def published() -> bool:
        d = await data(client, "{ myReviews { photos { isPublished } } }", token=author)
        return d["myReviews"][0]["photos"][0]["isPublished"]

    with monkeypatch.context() as patch:
        await _storage_cannot_move_files(patch)
        await upload_photo(client, author, review_id, jpeg_with_location())

        assert await published() is False  # Approved, but its files aren't public yet

    await sync_photo_files()

    assert await published() is True


async def test_others_see_a_reviews_photo_only_once_its_files_are_public(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.worker import sync_photo_files

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=5)
    reviews = f'{{ placeReviews(placeId: "{place_id}") {{ photos {{ id }} }} }}'
    with monkeypatch.context() as patch:
        await _storage_cannot_move_files(patch)
        photo = await upload_photo(client, author, review_id, jpeg_with_location())

        assert (await data(client, reviews))["placeReviews"] == [{"photos": []}]

    await sync_photo_files()

    assert (await data(client, reviews))["placeReviews"] == [{"photos": [{"id": photo["id"]}]}]
