"""Moderators overturn a Rejection by the Automated Check within 30 days (docs/adr/0006)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import data as gql_data
from tests.gql import sign_up_moderator
from tests.test_second_opinion import posted_review


async def rejected_review(client: httpx.AsyncClient, moderator: str, review_id: str) -> dict | None:
    """``review_id``'s entry in the Queue's Rejections by the Automated Check, paging; None if it isn't there."""
    offset = 0
    while True:
        d = await gql_data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ rejectedReviews {{ review {{ id }}"
            " checkVerdicts { stage outcome reason } } } }",
            token=moderator,
        )
        page = d["moderatorQueue"]["rejectedReviews"]
        found = next((q for q in page if q["review"]["id"] == review_id), None)
        if found or not page:
            return found
        offset += len(page)


async def test_a_review_the_check_rejected_is_listed_for_moderators_with_why(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    checker.reject("Advertising")

    review_id, _, _ = await posted_review(client, "Buy cheap watches at my stall")

    found = await rejected_review(client, await sign_up_moderator(client), review_id)
    assert found == {
        "review": {"id": review_id},
        "checkVerdicts": [{"stage": "FIRST_CHECK", "outcome": "REJECTED", "reason": "Advertising"}],
    }


async def overturn_review(client: httpx.AsyncClient, moderator: str, review_id: str) -> dict:
    """Overturn the Automated Check's Rejection of a Review; returns the raw GraphQL body."""
    from tests.gql import gql

    return await gql(
        client, f'mutation {{ overturnReviewRejection(reviewId: "{review_id}") {{ id moderationStatus }} }}', moderator
    )


async def test_a_moderator_overturning_the_checks_rejection_publishes_the_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.test_second_opinion import public_review_ids

    checker.reject("Advertising")
    review_id, place_id, _ = await posted_review(client, "The stall by the gate sells good watches")
    moderator = await sign_up_moderator(client)

    body = await overturn_review(client, moderator, review_id)

    assert body["data"]["overturnReviewRejection"] == {"id": review_id, "moderationStatus": "APPROVED"}
    assert await public_review_ids(client, place_id) == [review_id]
    assert await rejected_review(client, moderator, review_id) is None


async def review_rejected_days_ago(client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch, days: int) -> str:
    """A Review the Automated Check Rejected ``days`` ago (its job was lost, then the worker ran it back then)."""
    from datetime import datetime, timedelta

    import src.worker

    async def job_lost(*args, **kwargs):
        raise ConnectionError("Valkey is down")

    with monkeypatch.context() as patch:
        patch.setattr(src.worker.check_review, "kiq", job_lost)
        review_id, _, _ = await posted_review(client, "Buy cheap watches at my stall")
    checker.reject("Advertising")
    await src.worker.check_review(review_id, (datetime.utcnow() - timedelta(days=days)).isoformat())
    return review_id


async def test_a_rejection_older_than_30_days_can_no_longer_be_overturned(
    client: httpx.AsyncClient, checker: ScriptedChecker, monkeypatch
):
    review_id = await review_rejected_days_ago(client, checker, monkeypatch, days=31)
    moderator = await sign_up_moderator(client)

    body = await overturn_review(client, moderator, review_id)

    assert body["errors"][0]["message"] == "This Review wasn't Rejected by the Automated Check in the last 30 days"
    assert await rejected_review(client, moderator, review_id) is None


async def test_a_moderator_cannot_overturn_the_rejection_of_their_own_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.gql import create_place, sign_up

    checker.reject("Advertising")
    moderator = await sign_up_moderator(client)
    place_id = await create_place(client, await sign_up(client))
    d = await gql_data(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 4, tourismType: NATURE,'
        ' text: "Buy my watches"}) { id } }',
        token=moderator,
    )

    body = await overturn_review(client, moderator, d["createReview"]["id"])

    assert body["errors"][0]["message"] == "Another Moderator must decide on your own content"


async def test_a_rejection_by_the_look_after_reports_can_be_overturned(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.test_look_after_reports import hidden_by_reports

    review_id, _, _ = await posted_review(client, "The guide at the north gate overcharged us")
    checker.after_reports_rejects("Harassment")
    await hidden_by_reports(client, review_id)

    body = await overturn_review(client, await sign_up_moderator(client), review_id)

    assert body["data"]["overturnReviewRejection"]["moderationStatus"] == "APPROVED"


async def rejected_photo(client: httpx.AsyncClient, moderator: str, photo_id: str) -> dict | None:
    """``photo_id``'s entry in the Queue's Photos Rejected by the Automated Check, paging; None if not there."""
    offset = 0
    while True:
        d = await gql_data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ rejectedPhotos {{ photo {{ id }} viewUrl"
            " checkVerdicts { stage outcome reason } } } }",
            token=moderator,
        )
        page = d["moderatorQueue"]["rejectedPhotos"]
        found = next((q for q in page if q["photo"]["id"] == photo_id), None)
        if found or not page:
            return found
        offset += len(page)


async def photo_the_check_rejected(client: httpx.AsyncClient, checker: ScriptedChecker) -> tuple[dict, str]:
    """A Photo on an Approved Review that the Automated Check Rejected; returns (photo, place id)."""
    from tests.gql import create_place, review, sign_up
    from tests.photos import jpeg_with_location, upload_photo

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    checker.photo_outcome, checker.photo_reason = "REJECTED", "Shows a phone number"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    assert photo["moderationStatus"] == "REJECTED"
    return photo, place_id


async def test_a_photo_the_check_rejected_is_listed_for_moderators_with_a_private_link_to_its_cleaned_copy(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.photos import exif_of
    from tests.test_photo_reports import fetch_status

    photo, _ = await photo_the_check_rejected(client, checker)

    found = await rejected_photo(client, await sign_up_moderator(client), photo["id"])

    assert found is not None
    assert found["checkVerdicts"] == [{"stage": "FIRST_CHECK", "outcome": "REJECTED", "reason": "Shows a phone number"}]
    assert "hidden/" in found["viewUrl"]
    async with httpx.AsyncClient() as anyone:
        kept = await anyone.get(found["viewUrl"])
    assert kept.status_code == 200
    assert not exif_of(kept.content).get_ifd(0x8825)  # the cleaned copy: no GPS position
    assert await fetch_status(found["viewUrl"].split("?")[0]) != 200  # private


async def overturn_photo(client: httpx.AsyncClient, moderator: str, photo_id: str) -> dict:
    """Overturn the Automated Check's Rejection of a Photo; returns the raw GraphQL body."""
    from tests.gql import gql

    return await gql(
        client, f'mutation {{ overturnPhotoRejection(photoId: "{photo_id}") {{ id moderationStatus url }} }}', moderator
    )


async def test_a_moderator_overturning_the_checks_rejection_of_a_photo_puts_it_in_the_gallery(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_photo_reports import fetch_status, gallery_ids

    photo, place_id = await photo_the_check_rejected(client, checker)

    body = await overturn_photo(client, await sign_up_moderator(client), photo["id"])

    assert body["data"]["overturnPhotoRejection"]["moderationStatus"] == "APPROVED"
    assert photo["id"] in await gallery_ids(client, place_id)
    assert await fetch_status(body["data"]["overturnPhotoRejection"]["url"]) == 200


async def test_a_rejected_photos_kept_copy_is_deleted_once_30_days_have_passed(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from datetime import datetime, timedelta

    from src.worker import delete_expired_rejected_photos
    from tests.test_photo_reports import fetch_status

    photo, _ = await photo_the_check_rejected(client, checker)
    found = await rejected_photo(client, await sign_up_moderator(client), photo["id"])
    assert found is not None
    assert await fetch_status(found["viewUrl"]) == 200

    await delete_expired_rejected_photos((datetime.utcnow() + timedelta(days=29)).isoformat())
    assert await fetch_status(found["viewUrl"]) == 200  # still overturnable: kept

    await delete_expired_rejected_photos((datetime.utcnow() + timedelta(days=31)).isoformat())
    assert await fetch_status(found["viewUrl"]) == 404


async def test_overturning_a_reviews_rejection_brings_back_the_photos_rejected_with_it(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from datetime import datetime, timedelta

    from src.worker import check_review
    from tests.photos import jpeg_with_location, upload_photo
    from tests.test_photo_reports import fetch_status, gallery_ids

    checker.fail()  # the Review waits for its check while its Photo is approved
    review_id, place_id, author = await posted_review(client, "The stall by the gate sells good watches")
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    checker.reject("Advertising")
    await check_review(review_id, (datetime.utcnow() + timedelta(minutes=2)).isoformat())
    assert photo["id"] not in await gallery_ids(client, place_id)
    moderator = await sign_up_moderator(client)
    assert await rejected_photo(client, moderator, photo["id"]) is None  # it comes back with its Review

    await overturn_review(client, moderator, review_id)

    assert photo["id"] in await gallery_ids(client, place_id)
    assert await fetch_status(photo["url"]) == 200


async def test_a_moderators_rejection_after_an_overturn_cannot_itself_be_overturned(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.test_look_after_reports import hidden_by_reports
    from tests.test_moderator_queue import moderate_review

    checker.reject("Advertising")
    review_id, _, _ = await posted_review(client, "The stall by the gate sells good watches")
    moderator = await sign_up_moderator(client)
    await overturn_review(client, moderator, review_id)
    await hidden_by_reports(client, review_id)  # the check is unsure: a Moderator decides
    assert not (await moderate_review(client, moderator, review_id, "REJECT", "Spam after all")).get("errors")

    body = await overturn_review(client, await sign_up_moderator(client), review_id)

    assert body["errors"][0]["message"] == "This Review wasn't Rejected by the Automated Check in the last 30 days"
    assert await rejected_review(client, moderator, review_id) is None


async def test_a_photo_rejected_by_the_look_after_reports_can_be_overturned(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_look_after_reports import photo_hidden_by_reports
    from tests.test_photo_reports import gallery_ids, published_photo

    photo, place_id, _ = await published_photo(client)
    checker.after_reports_rejects("Nudity")
    await photo_hidden_by_reports(client, photo["id"])

    body = await overturn_photo(client, await sign_up_moderator(client), photo["id"])

    assert body["data"]["overturnPhotoRejection"]["moderationStatus"] == "APPROVED"
    assert photo["id"] in await gallery_ids(client, place_id)


async def test_a_photo_cannot_be_overturned_while_its_review_is_rejected(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from datetime import datetime, timedelta

    from src.worker import check_review
    from tests.photos import jpeg_with_location, upload_photo

    checker.fail()  # the Review waits for its check
    review_id, _, author = await posted_review(client, "The stall by the gate sells good watches")
    checker.photo_outcome, checker.photo_reason = "REJECTED", "Shows a phone number"
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    checker.reject("Advertising")
    await check_review(review_id, (datetime.utcnow() + timedelta(minutes=2)).isoformat())
    moderator = await sign_up_moderator(client)

    body = await overturn_photo(client, moderator, photo["id"])

    assert body["errors"][0]["message"] == "Its Review is Rejected: overturn that first"
    assert await rejected_photo(client, moderator, photo["id"]) is None


async def test_a_photo_cannot_be_overturned_once_its_review_has_10_photos_again(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.gql import create_place, review, sign_up
    from tests.photos import jpeg_with_location, upload_photo

    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    checker.photo_outcome, checker.photo_reason = "REJECTED", "Shows a phone number"
    rejected = await upload_photo(client, author, review_id, jpeg_with_location(64, 48))
    checker.photo_outcome = "APPROVED"
    for _ in range(10):  # the Rejected one doesn't count, so the author fills the Review up again
        await upload_photo(client, author, review_id, jpeg_with_location(64, 48))

    body = await overturn_photo(client, await sign_up_moderator(client), rejected["id"])

    assert body["errors"][0]["message"] == "Its Review already has 10 Photos"


async def test_overturning_a_review_brings_back_a_photo_whose_files_had_not_moved_yet(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.repositories.photo_storage_repository import PhotoStorageRepository
    from tests.photos import jpeg_with_location, upload_photo
    from tests.test_look_after_reports import hidden_by_reports
    from tests.test_photo_reports import gallery_ids

    review_id, place_id, author = await posted_review(client, "The stall by the gate sells good watches")
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    checker.after_reports_rejects("Advertising")

    async def storage_down(*args, **kwargs):
        raise ConnectionError("storage is down")

    with monkeypatch.context() as patch:
        patch.setattr(PhotoStorageRepository, "move_files", storage_down)  # its files stay where they were
        await hidden_by_reports(client, review_id)

    await overturn_review(client, await sign_up_moderator(client), review_id)

    assert photo["id"] in await gallery_ids(client, place_id)
