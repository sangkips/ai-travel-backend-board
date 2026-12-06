"""Reports of Photos: at 3 a Photo is hidden, its public files included (see GLOSSARY.md: Report)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, gql, review, sign_up, sign_up_moderator
from tests.photos import exif_of, jpeg_with_location, upload_photo


async def report_photo(client: httpx.AsyncClient, token: str, photo_id: str, reason: str = "EXPLICIT") -> dict:
    """Report a Photo; returns the raw GraphQL body."""
    resp = await client.post(
        "/graphql",
        json={"query": f'mutation {{ reportPhoto(photoId: "{photo_id}", reason: {reason}) }}'},
        headers={"Authorization": f"Bearer {token}"},
    )
    return resp.json()


async def published_photo(client: httpx.AsyncClient) -> tuple[dict, str, str]:
    """An Approved Photo in a Place's gallery; returns (photo, place id, author token)."""
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    review_id = await review(client, author, place_id, safety=4)
    photo = await upload_photo(client, author, review_id, jpeg_with_location())
    assert photo["moderationStatus"] == "APPROVED"
    return photo, place_id, author


async def gallery_ids(client: httpx.AsyncClient, place_id: str) -> set[str]:
    d = await data(client, f'{{ place(placeId: "{place_id}") {{ photos(limit: 50) {{ id }} }} }}')
    return {p["id"] for p in d["place"]["photos"]}


async def fetch_status(url: str) -> int:
    async with httpx.AsyncClient() as anyone:
        return (await anyone.get(url)).status_code


async def test_a_photo_reported_by_three_users_leaves_the_gallery_and_its_files_go_private(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    photo, place_id, _ = await published_photo(client)
    assert await fetch_status(photo["url"]) == 200

    for _ in range(3):
        assert not (await report_photo(client, await sign_up(client), photo["id"])).get("errors")

    assert photo["id"] not in await gallery_ids(client, place_id)
    assert await fetch_status(photo["url"]) != 200


async def test_authors_cannot_report_their_own_photo(client: httpx.AsyncClient, checker: ScriptedChecker, storage):
    photo, _, author = await published_photo(client)

    reply = await report_photo(client, author, photo["id"])

    assert reply["errors"][0]["message"] == "You can't report your own Photo"


async def queued_photo(client: httpx.AsyncClient, token: str, photo_id: str) -> dict | None:
    """The queue entry for ``photo_id``, paging through the queue (other tests leave items in it)."""
    offset = 0
    while True:
        d = await data(
            client,
            f"{{ moderatorQueue(limit: 50, offset: {offset}) {{ photos {{ photo {{ id moderationStatus }}"
            " reportReasons viewUrl } } }",
            token=token,
        )
        page = d["moderatorQueue"]["photos"]
        found = next((q for q in page if q["photo"]["id"] == photo_id), None)
        if found or not page:
            return found
        offset += len(page)


async def test_moderators_see_hidden_photos_through_a_private_link(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    photo, _, _ = await published_photo(client)
    for reason in ("EXPLICIT", "EXPLICIT", "ABUSIVE"):
        await report_photo(client, await sign_up(client), photo["id"], reason)

    queued = await queued_photo(client, await sign_up_moderator(client), photo["id"])

    assert queued is not None
    assert sorted(queued["reportReasons"]) == ["ABUSIVE", "EXPLICIT", "EXPLICIT"]
    async with httpx.AsyncClient() as moderator_browser:
        assert (await moderator_browser.get(queued["viewUrl"])).status_code == 200


async def test_moderators_see_a_photo_the_automated_check_could_not_decide(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    assert photo["moderationStatus"] == "NEEDS_REVIEW"

    queued = await queued_photo(client, await sign_up_moderator(client), photo["id"])

    assert queued is not None
    async with httpx.AsyncClient() as moderator_browser:
        assert (await moderator_browser.get(queued["viewUrl"])).status_code == 200


async def moderate_photo(client: httpx.AsyncClient, token: str, photo_id: str, decision: str, reason: str = "") -> dict:
    """Decide on a queued Photo; returns the raw GraphQL body."""
    why = f', reason: "{reason}"' if reason else ""
    return await gql(
        client,
        f'mutation {{ moderatePhoto(photoId: "{photo_id}", decision: {decision}{why}) {{ id moderationStatus }} }}',
        token=token,
    )


async def hidden_photo(client: httpx.AsyncClient) -> tuple[dict, str, str]:
    """A published Photo hidden by Reports; returns (photo, place id, author token)."""
    photo, place_id, author = await published_photo(client)
    for _ in range(3):
        await report_photo(client, await sign_up(client), photo["id"])
    return photo, place_id, author


async def test_a_moderator_restoring_a_hidden_photo_republishes_it(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    photo, place_id, _ = await hidden_photo(client)

    body = await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")

    assert body["data"]["moderatePhoto"]["moderationStatus"] == "APPROVED"
    assert photo["id"] in await gallery_ids(client, place_id)
    assert await fetch_status(photo["url"]) == 200


async def test_a_moderator_rejecting_a_photo_deletes_its_files_and_tells_its_author_why(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    photo, _, author = await hidden_photo(client)
    moderator = await sign_up_moderator(client)
    queued = await queued_photo(client, moderator, photo["id"])
    assert queued is not None

    await moderate_photo(client, moderator, photo["id"], "REJECT", "Shows a person without consent")

    assert await fetch_status(queued["viewUrl"]) == 404
    d = await data(client, "{ notifications { kind photoId reason } }", token=author)
    assert d["notifications"] == [
        {"kind": "PHOTO_REJECTED", "photoId": photo["id"], "reason": "Shows a person without consent"}
    ]


async def test_a_moderator_approving_a_photo_the_check_could_not_decide_publishes_it_cleaned(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())

    body = await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")

    assert body["data"]["moderatePhoto"]["moderationStatus"] == "APPROVED"
    assert photo["id"] in await gallery_ids(client, place_id)
    async with httpx.AsyncClient() as anyone:
        published = await anyone.get(photo["url"])
    assert published.status_code == 200
    assert not exif_of(published.content)  # cleaned like any other Photo: no location or camera details


async def test_rejecting_a_photo_the_check_could_not_decide_deletes_its_original(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    moderator = await sign_up_moderator(client)
    queued = await queued_photo(client, moderator, photo["id"])
    assert queued is not None

    await moderate_photo(client, moderator, photo["id"], "REJECT", "Not taken at this Place")

    assert await fetch_status(queued["viewUrl"]) == 404  # the original, with its location, is gone


async def test_moderators_cannot_decide_on_their_own_photo(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Mutation-verified: same rule as Reviews, checked separately for Photos.
    place_id = await create_place(client, await sign_up(client))
    moderator = await sign_up_moderator(client)
    photo = await upload_photo(
        client, moderator, await review(client, moderator, place_id, safety=4), jpeg_with_location()
    )
    for _ in range(3):
        await report_photo(client, await sign_up(client), photo["id"])

    body = await moderate_photo(client, moderator, photo["id"], "APPROVE")

    assert body["errors"][0]["message"] == "Another Moderator must decide on your own content"


async def test_the_queue_shows_only_a_photos_reports_since_the_last_decision(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Mutation-verified: the Photo half of the open-Reports filter.
    photo, _, _ = await hidden_photo(client)  # three EXPLICIT Reports
    moderator = await sign_up_moderator(client)
    await moderate_photo(client, moderator, photo["id"], "APPROVE")
    for _ in range(3):
        await report_photo(client, await sign_up(client), photo["id"], "ABUSIVE")

    queued = await queued_photo(client, moderator, photo["id"])

    assert queued is not None
    assert queued["reportReasons"] == ["ABUSIVE"] * 3


async def test_approving_a_photo_whose_original_is_gone_says_so(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import uuid

    from src.repositories.photo_storage_repository import PhotoStorageRepository

    checker.photo_outcome, checker.photo_reason = "NEEDS_REVIEW", "Unclear"
    place_id = await create_place(client, await sign_up(client))
    author = await sign_up(client)
    photo = await upload_photo(client, author, await review(client, author, place_id, safety=4), jpeg_with_location())
    await PhotoStorageRepository().delete_upload(uuid.UUID(photo["id"]))  # e.g. expired by the lifecycle rule

    body = await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")

    assert body["errors"][0]["message"] == "The uploaded original is gone, so this Photo can only be rejected"


async def test_a_photo_whose_files_were_half_moved_can_still_be_hidden_and_restored(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    import os

    photo, place_id, _ = await published_photo(client)
    public, private = os.environ["PHOTO_PUBLIC_BUCKET"], os.environ["PHOTO_INCOMING_BUCKET"]
    # An earlier hide copied both files, deleted the full-size one, then failed before the thumbnail.
    for key in (f"photos/{photo['id']}", f"thumbnails/{photo['id']}"):
        storage.copy_object(CopySource={"Bucket": public, "Key": key}, Bucket=private, Key=f"hidden/{key}")
    storage.delete_object(Bucket=public, Key=f"photos/{photo['id']}")

    replies = [await report_photo(client, await sign_up(client), photo["id"]) for _ in range(3)]

    assert [r.get("errors") for r in replies] == [None, None, None]
    assert photo["id"] not in await gallery_ids(client, place_id)
    await moderate_photo(client, await sign_up_moderator(client), photo["id"], "APPROVE")
    assert await fetch_status(photo["url"]) == 200


async def test_a_photo_not_yet_published_cannot_be_reported(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, monkeypatch
):
    from src.repositories.photo_storage_repository import PhotoStorageRepository

    async def outage(self, *args, **kwargs):
        raise ConnectionError("object storage unreachable")

    monkeypatch.setattr(PhotoStorageRepository, "move_files", outage)  # its files can't be made public yet
    photo, _, _ = await published_photo(client)

    reply = await report_photo(client, await sign_up(client), photo["id"])

    assert reply["errors"][0]["message"] == f"Photo {photo['id']} not found"  # nobody could have seen it
