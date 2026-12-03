"""The process_photo worker task and photo sweeps, called directly with real image bytes."""

import asyncio
from datetime import datetime, timedelta

import httpx

from src.worker import discard_abandoned_uploads, process_photo, sweep_pending_photos
from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, gql, review, sign_up
from tests.photos import jpeg_with_location, size_of, upload_photo


async def _reviewer(client: httpx.AsyncClient) -> tuple[str, str]:
    """Sign up a reviewer with an Approved Review; return (token, review id)."""
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    return author, await review(client, author, place_id, safety=4)


async def _status(client: httpx.AsyncClient, author: str, photo_id: str) -> dict:
    d = await data(client, "{ myReviews { photos { id moderationStatus moderationReason } } }", token=author)
    return next(p for r in d["myReviews"] for p in r["photos"] if p["id"] == photo_id)


def _later(**delta: float) -> str:
    return (datetime.utcnow() + timedelta(**delta)).isoformat()


async def test_processing_an_already_decided_photo_changes_nothing(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    await process_photo(photo["id"])

    assert len(checker.checked_photos) == 1


async def test_a_photo_whose_check_failed_is_retried_once_its_retry_time_comes(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    checker.photo_outcome = "UNAVAILABLE"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    assert photo["moderationStatus"] == "PENDING"
    checker.photo_outcome = "APPROVED"

    assert photo["id"] not in await sweep_pending_photos(_later(seconds=30))
    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "PENDING"

    assert photo["id"] in await sweep_pending_photos(_later(minutes=2))
    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "APPROVED"


async def test_a_photo_whose_processing_job_was_lost_waits_out_the_grace_period(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    import src.worker

    author, review_id = await _reviewer(client)

    async def job_lost(*args, **kwargs):
        raise ConnectionError("valkey unreachable")

    with monkeypatch.context() as patch:
        patch.setattr(src.worker.process_photo, "kiq", job_lost)
        photo = await upload_photo(client, author, review_id, jpeg_with_location())
    assert photo["moderationStatus"] == "PENDING"

    assert photo["id"] not in await sweep_pending_photos(_later(minutes=1))  # its first job may still be on the way
    assert photo["id"] in await sweep_pending_photos(_later(minutes=3))
    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "APPROVED"


async def test_a_photo_is_only_checked_once_even_if_queued_twice(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    checker.photo_outcome = "UNAVAILABLE"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    checker.photo_outcome = "APPROVED"
    checker.delay = 0.3

    later = _later(minutes=2)
    await asyncio.gather(process_photo(photo["id"], later), process_photo(photo["id"], later))

    assert len(checker.checked_photos) == 2  # the failed first check, then exactly one more
    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "APPROVED"


async def test_the_sweeper_leaves_a_photo_alone_while_it_is_being_processed(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    checker.photo_outcome = "UNAVAILABLE"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())  # retry due after 1 minute
    checker.photo_outcome = "APPROVED"
    checker.delay = 0.5

    running = asyncio.create_task(process_photo(photo["id"], _later(minutes=2)))
    await asyncio.sleep(0.3)  # the job has claimed the photo and is waiting on the checker
    swept = await sweep_pending_photos(_later(minutes=3))
    await running

    assert photo["id"] not in swept


async def test_a_photo_the_check_cannot_reach_for_a_day_goes_to_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Regression guard: the 24-hour hand-off is the rule Reviews already use (next_attempt_at).
    author, review_id = await _reviewer(client)
    checker.photo_outcome = "UNAVAILABLE"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    await process_photo(photo["id"], _later(hours=25))

    assert await _status(client, author, photo["id"]) == {
        "id": photo["id"],
        "moderationStatus": "NEEDS_REVIEW",
        "moderationReason": "The Automated Check was unavailable for 24 hours",
    }


async def test_an_upload_that_is_not_an_image_is_rejected(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    author, review_id = await _reviewer(client)

    photo = await upload_photo(client, author, review_id, b"%PDF-1.7 definitely not a photo")

    assert photo["moderationStatus"] == "REJECTED"
    assert photo["moderationReason"] == "Not a readable JPEG, PNG or WebP image"
    assert checker.checked_photos == []


async def test_a_photo_taken_sideways_is_published_upright(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Regression guard for the exif_transpose added in the first cycle (verified by removing it).
    author, review_id = await _reviewer(client)
    # Orientation 6: the sensor stored it landscape, but the phone was held upright.
    photo = await upload_photo(client, author, review_id, jpeg_with_location(1600, 1200, orientation=6))

    async with httpx.AsyncClient() as anyone:
        published = (await anyone.get(photo["url"])).raise_for_status().content

    assert size_of(published) == (1200, 1600)


async def test_a_photo_is_served_as_the_format_its_bytes_are_in(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)

    photo = await upload_photo(client, author, review_id, jpeg_with_location(), content_type="image/png")

    async with httpx.AsyncClient() as anyone:
        published = (await anyone.get(photo["url"])).raise_for_status()
    assert published.headers["content-type"] == "image/jpeg"
    assert published.content.startswith(b"\xff\xd8")  # JPEG magic number


async def test_an_image_with_huge_dimensions_is_rejected_before_it_is_decoded(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import io

    from PIL import Image

    author, review_id = await _reviewer(client)
    bomb = io.BytesIO()
    Image.new("1", (9000, 9000)).save(bomb, "PNG")  # 81 megapixels in a few kilobytes

    photo = await upload_photo(client, author, review_id, bomb.getvalue(), content_type="image/png")

    assert photo["moderationStatus"] == "REJECTED"
    assert photo["moderationReason"] == "Photos can be at most 60 megapixels"
    assert checker.checked_photos == []


async def _request_upload(client: httpx.AsyncClient, token: str, review_id: str) -> dict:
    return await gql(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg") {{ photoId }} }}',
        token=token,
    )


async def test_uploads_never_confirmed_are_discarded_and_free_their_places(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    for _ in range(10):
        await _request_upload(client, author, review_id)

    await discard_abandoned_uploads(_later(minutes=30))  # their upload links may still be in use
    assert "errors" in await _request_upload(client, author, review_id)

    assert await discard_abandoned_uploads(_later(hours=2)) >= 10

    assert "errors" not in await _request_upload(client, author, review_id)


async def test_a_multi_frame_camera_jpeg_is_published_as_a_jpeg(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import io

    from PIL import Image

    author, review_id = await _reviewer(client)
    mpo = io.BytesIO()  # what many Samsung and Fujifilm cameras write: a JPEG with extra frames
    Image.new("RGB", (800, 600), (200, 30, 30)).save(
        mpo, "MPO", save_all=True, append_images=[Image.new("RGB", (160, 120))]
    )

    photo = await upload_photo(client, author, review_id, mpo.getvalue())

    assert photo["moderationStatus"] == "APPROVED"
    async with httpx.AsyncClient() as anyone:
        published = (await anyone.get(photo["url"])).raise_for_status()
    assert published.headers["content-type"] == "image/jpeg"


async def test_a_palette_png_keeps_its_colours(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    import io

    from PIL import Image

    author, review_id = await _reviewer(client)
    png = io.BytesIO()
    Image.new("RGB", (64, 64), (255, 0, 0)).convert("P").save(png, "PNG")

    photo = await upload_photo(client, author, review_id, png.getvalue(), content_type="image/png")

    async with httpx.AsyncClient() as anyone:
        published = (await anyone.get(photo["url"])).raise_for_status().content
    assert Image.open(io.BytesIO(published)).convert("RGB").getpixel((0, 0)) == (255, 0, 0)


async def test_a_photos_colour_profile_is_kept(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    import io

    from PIL import Image, ImageCms

    author, review_id = await _reviewer(client)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    jpeg = io.BytesIO()
    Image.new("RGB", (800, 600), (10, 90, 200)).save(jpeg, "JPEG", icc_profile=profile)

    photo = await upload_photo(client, author, review_id, jpeg.getvalue())

    async with httpx.AsyncClient() as anyone:
        published = (await anyone.get(photo["url"])).raise_for_status().content
    assert Image.open(io.BytesIO(published)).info.get("icc_profile") == profile


async def test_a_file_swapped_in_after_confirming_cannot_get_past_the_size_limit(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    author, review_id = await _reviewer(client)
    d = await data(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg")'
        " { photoId uploadUrl } }",
        token=author,
    )
    photo_id, upload_url = d["requestPhotoUpload"]["photoId"], d["requestPhotoUpload"]["uploadUrl"]
    async with httpx.AsyncClient() as phone:
        (
            await phone.put(upload_url, content=jpeg_with_location(), headers={"Content-Type": "image/jpeg"})
        ).raise_for_status()
        checker.photo_outcome = "UNAVAILABLE"  # the first processing fails, so the Photo waits for a retry
        await data(client, f'mutation {{ confirmPhotoUpload(photoId: "{photo_id}") {{ id }} }}', token=author)
        big = b"\xff" * (10 * 1024 * 1024 + 1)
        (await phone.put(upload_url, content=big, headers={"Content-Type": "image/jpeg"})).raise_for_status()
    checker.photo_outcome = "APPROVED"

    await process_photo(photo_id, _later(minutes=2))

    assert await _status(client, author, photo_id) == {
        "id": photo_id,
        "moderationStatus": "REJECTED",
        "moderationReason": "Photos can be at most 10 MB",
    }


async def test_a_photo_held_for_a_moderator_keeps_its_private_original(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import os

    author, review_id = await _reviewer(client)
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear whether it shows a weapon"

    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    assert photo["moderationStatus"] == "NEEDS_REVIEW"
    kept = storage.list_objects_v2(Bucket=os.environ["PHOTO_INCOMING_BUCKET"], Prefix=f"incoming/{photo['id']}")
    assert kept.get("KeyCount", 0) == 1


async def test_cleaning_a_large_photo_does_not_stall_the_workers_other_jobs(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import time

    author, review_id = await _reviewer(client)
    checker.photo_outcome = "UNAVAILABLE"
    photo = await upload_photo(client, author, review_id, jpeg_with_location(9000, 6000))  # 54 megapixels
    checker.photo_outcome = "APPROVED"
    gaps: list[float] = []

    async def other_job() -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.01)
            gaps.append(time.monotonic() - last)
            last = time.monotonic()

    ticking = asyncio.create_task(other_job())
    await process_photo(photo["id"], _later(minutes=2))
    ticking.cancel()

    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "APPROVED"
    assert max(gaps) < 0.25


async def test_the_automated_check_sees_a_downscaled_copy(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    author, review_id = await _reviewer(client)

    await upload_photo(client, author, review_id, jpeg_with_location(4000, 3000))

    [checked] = checker.checked_photos
    assert max(size_of(checked)) == 1536  # well inside the provider's request limit, whatever was uploaded


async def test_the_automated_check_sees_exactly_what_viewers_will_see_of_a_transparent_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import io

    from PIL import Image

    author, review_id = await _reviewer(client)
    # Black everywhere, with the picture carried only by the alpha channel: on a light page,
    # viewers would see the shape while a check that ignored alpha would see a black square.
    sneaky = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    sneaky.paste((0, 0, 0, 255), (16, 16, 48, 48))
    png = io.BytesIO()
    sneaky.save(png, "PNG")

    photo = await upload_photo(client, author, review_id, png.getvalue(), content_type="image/png")

    async with httpx.AsyncClient() as anyone:
        published = Image.open(io.BytesIO((await anyone.get(photo["url"])).raise_for_status().content))
    checked = Image.open(io.BytesIO(checker.checked_photos[0])).convert("RGB")
    assert published.mode == "RGB"  # published opaque: transparent areas flattened onto white
    assert published.getpixel((0, 0)) == (255, 255, 255)
    assert published.getpixel((32, 32)) == (0, 0, 0)
    assert checked.getpixel((0, 0)) == (255, 255, 255)
    assert checked.getpixel((32, 32)) == (0, 0, 0)


async def test_a_published_jpeg_keeps_high_quality(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    import io

    from PIL import Image

    author, review_id = await _reviewer(client)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    async with httpx.AsyncClient() as anyone:
        published = Image.open(io.BytesIO((await anyone.get(photo["url"])).raise_for_status().content))
    # The luminance table's first step is 3 at quality 90 and 8 at Pillow's default 75.
    assert published.quantization[0][0] <= 3  # type: ignore[attr-defined]


async def test_a_small_photos_thumbnail_is_not_enlarged(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    # Regression guard for _at_most (verified by letting it enlarge).
    author, review_id = await _reviewer(client)
    await upload_photo(client, author, review_id, jpeg_with_location(160, 120))

    d = await data(client, "{ myReviews { photos { thumbnailUrl } } }", token=author)
    async with httpx.AsyncClient() as anyone:
        thumb = (await anyone.get(d["myReviews"][0]["photos"][0]["thumbnailUrl"])).raise_for_status().content

    assert size_of(thumb) == (160, 120)


async def test_a_photo_whose_files_cannot_be_stored_for_a_day_goes_to_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    author, review_id = await _reviewer(client)

    async def storage_outage(self, *args, **kwargs):
        raise ConnectionError("object storage unreachable")

    monkeypatch.setattr(PhotoStorageRepository, "publish", storage_outage)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())

    await process_photo(photo["id"], _later(hours=25))

    assert (await _status(client, author, photo["id"]))["moderationStatus"] == "NEEDS_REVIEW"
