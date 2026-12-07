"""A Review's Photos follow it: their files are public only while the Review is Approved (docs/adr/0004, 0005)."""

from datetime import datetime, timedelta

import httpx

from src.worker import check_review, process_photo, sync_photo_files
from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, review, sign_up, sign_up_moderator
from tests.photos import jpeg_with_location, upload_photo
from tests.test_moderator_queue import moderate_review
from tests.test_photo_reports import fetch_status, moderate_photo, report_photo
from tests.test_reports import report_review


async def review_with_photo(client: httpx.AsyncClient) -> tuple[str, dict, str]:
    """An Approved Review with one published Photo; returns (review id, photo, author token)."""
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    assert await fetch_status(photo["url"]) == 200
    return review_id, photo, author


async def hide_by_reports(client: httpx.AsyncClient, review_id: str) -> None:
    for _ in range(3):
        assert not (await report_review(client, await sign_up(client), review_id)).get("errors")


async def test_hiding_a_review_takes_its_photos_files_down_too(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    review_id, photo, _ = await review_with_photo(client)

    await hide_by_reports(client, review_id)

    assert await fetch_status(photo["url"]) != 200


async def test_restoring_a_review_brings_its_photos_back(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    review_id, photo, _ = await review_with_photo(client)
    await hide_by_reports(client, review_id)

    await moderate_review(client, await sign_up_moderator(client), review_id, "APPROVE")

    assert await fetch_status(photo["url"]) == 200


def stored_keys(storage, photo_id: str) -> list[str]:
    """Every file kept anywhere for a Photo."""
    import os

    keys = []
    for bucket in (os.environ["PHOTO_INCOMING_BUCKET"], os.environ["PHOTO_PUBLIC_BUCKET"]):
        for obj in storage.list_objects_v2(Bucket=bucket).get("Contents", []):
            if obj["Key"].endswith(photo_id):
                keys.append(f"{bucket}/{obj['Key']}")
    return keys


async def test_rejecting_a_review_rejects_its_photos_and_deletes_their_files(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    review_id, photo, author = await review_with_photo(client)
    await hide_by_reports(client, review_id)

    await moderate_review(client, await sign_up_moderator(client), review_id, "REJECT", "Fake visit")

    mine = await data(client, "{ myReviews(limit: 50) { id photos { id moderationStatus moderationReason } } }", author)
    [own] = [r for r in mine["myReviews"] if r["id"] == review_id]
    assert own["photos"] == [
        {"id": photo["id"], "moderationStatus": "REJECTED", "moderationReason": "Its Review was rejected"}
    ]
    assert stored_keys(storage, photo["id"]) == []
    d = await data(client, "{ notifications { kind } }", token=author)
    assert [n["kind"] for n in d["notifications"]] == ["REVIEW_REJECTED"]


async def pending_review_with_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, expect: str = "APPROVED"
) -> tuple[str, dict]:
    """A Review stuck Pending (its check is unavailable) with an Approved Photo; returns (review id, photo)."""
    checker.fail()
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    d = await data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        ' text: "Lovely"}) { id moderationStatus } }',
        token=author,
    )
    assert d["createReview"]["moderationStatus"] == "PENDING"
    photo = await upload_photo(client, author, d["createReview"]["id"], jpeg_with_location())
    assert photo["moderationStatus"] == expect
    return d["createReview"]["id"], photo


async def test_a_photo_goes_public_only_once_its_review_is_approved(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    review_id, photo = await pending_review_with_photo(client, checker)
    assert await fetch_status(photo["url"]) != 200

    checker.approve()
    await check_review(review_id, (datetime.utcnow() + timedelta(hours=1)).isoformat())  # past the retry backoff

    assert await fetch_status(photo["url"]) == 200


async def test_the_automated_check_rejecting_a_review_keeps_its_photos_files_privately_for_30_days(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Regression guard (mutation-verified): the worker's Review check wires in the Review's Photos.
    # Kept in case a Moderator overturns the Rejection (docs/adr/0006), then deleted.
    from src.worker import delete_expired_rejected_photos

    review_id, photo = await pending_review_with_photo(client, checker)

    checker.reject("Spam")
    await check_review(review_id, (datetime.utcnow() + timedelta(hours=1)).isoformat())

    assert stored_keys(storage, photo["id"])
    assert all("/hidden/" in key for key in stored_keys(storage, photo["id"]))
    await delete_expired_rejected_photos((datetime.utcnow() + timedelta(days=31)).isoformat())
    assert stored_keys(storage, photo["id"]) == []


async def test_approving_a_photo_keeps_it_private_while_its_review_is_hidden(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    review_id, photo, _ = await review_with_photo(client)
    for _ in range(3):
        await report_photo(client, await sign_up(client), photo["id"])
    await hide_by_reports(client, review_id)

    await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")

    assert await fetch_status(photo["url"]) != 200


async def test_approving_an_undecided_photo_of_a_pending_review_keeps_it_private(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Mutation-verified: the never-published branch follows the same rule.
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear"
    _, photo = await pending_review_with_photo(client, checker, expect="NEEDS_REVIEW")

    await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")

    assert await fetch_status(photo["url"]) != 200


async def test_a_photo_whose_files_are_gone_does_not_block_its_review(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import os

    review_id, photo, _ = await review_with_photo(client)
    for key in (f"photos/{photo['id']}", f"thumbnails/{photo['id']}"):  # e.g. removed by hand
        storage.delete_object(Bucket=os.environ["PHOTO_PUBLIC_BUCKET"], Key=key)

    await hide_by_reports(client, review_id)
    body = await moderate_review(client, await sign_up_moderator(client), review_id, "APPROVE")

    assert body["data"]["moderateReview"]["moderationStatus"] == "APPROVED"


async def test_a_failed_file_move_does_not_block_the_decision_and_the_sweeper_retries_it(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    review_id, photo, _ = await review_with_photo(client)

    async def storage_outage(self, photo_id, to):
        raise ConnectionError("object storage unreachable")

    with monkeypatch.context() as outage:
        outage.setattr(PhotoStorageRepository, "move_files", storage_outage)
        await hide_by_reports(client, review_id)  # the Review is hidden all the same
    assert await fetch_status(photo["url"]) == 200  # its Photo's move is still owed

    await sync_photo_files()

    assert await fetch_status(photo["url"]) != 200


async def test_a_photo_being_checked_when_its_review_is_rejected_stays_rejected(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Mutation-verified: fails without process()'s "still Pending?" guard.
    import asyncio

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    await hide_by_reports(client, review_id)
    d = await data(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "image/jpeg")'
        " { photoId uploadUrl } }",
        token=author,
    )
    photo_id, upload_url = d["requestPhotoUpload"]["photoId"], d["requestPhotoUpload"]["uploadUrl"]
    async with httpx.AsyncClient() as phone:
        await phone.put(upload_url, content=jpeg_with_location(), headers={"Content-Type": "image/jpeg"})
    checker.delay = 1.0  # the Automated Check is slow
    moderator = await sign_up_moderator(client)

    async def reject_meanwhile():
        await asyncio.sleep(0.3)
        await moderate_review(client, moderator, review_id, "REJECT", "Fake visit")

    await asyncio.gather(
        data(client, f'mutation {{ confirmPhotoUpload(photoId: "{photo_id}") {{ id }} }}', token=author),
        reject_meanwhile(),
    )

    mine = await data(client, "{ myReviews(limit: 50) { id photos { id moderationStatus } } }", author)
    [own] = [r for r in mine["myReviews"] if r["id"] == review_id]
    assert own["photos"] == [{"id": photo_id, "moderationStatus": "REJECTED"}]
    assert stored_keys(storage, photo_id) == []


async def test_a_photo_giving_up_as_its_review_is_rejected_stays_rejected(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Mutation-verified: a failed check records its retry only if the Photo is still Pending.
    import asyncio

    review_id, _, author = await review_with_photo(client)
    checker.photo_outcome = "UNAVAILABLE"
    pending = await upload_photo(client, author, review_id, jpeg_with_location())
    await hide_by_reports(client, review_id)
    checker.delay = 1.0
    moderator = await sign_up_moderator(client)

    async def reject_meanwhile():
        await asyncio.sleep(0.3)
        await moderate_review(client, moderator, review_id, "REJECT", "Fake visit")

    await asyncio.gather(
        process_photo(pending["id"], (datetime.utcnow() + timedelta(hours=25)).isoformat()), reject_meanwhile()
    )

    mine = await data(client, "{ myReviews(limit: 50) { id photos { id moderationStatus } } }", author)
    [own] = [r for r in mine["myReviews"] if r["id"] == review_id]
    assert {"id": pending["id"], "moderationStatus": "REJECTED"} in own["photos"]
