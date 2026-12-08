"""The look after Reports: when Reports hide an item, the Automated Check looks again (docs/adr/0006)."""

import httpx

from tests.conftest import ScriptedChecker
from tests.gql import create_place, data, review, sign_up, sign_up_moderator
from tests.test_check_verdicts import queued_photo_verdicts, queued_review_verdicts
from tests.test_reports import report_review
from tests.test_second_opinion import posted_review, public_review_ids


async def hidden_by_reports(client: httpx.AsyncClient, review_id: str, reasons=("SPAM", "ABUSIVE", "SPAM")) -> None:
    """Three users Report a Review, which hides it."""
    for reason in reasons:
        assert not (await report_review(client, await sign_up(client), review_id, reason)).get("errors")


async def test_a_reported_review_the_check_finds_fine_is_restored(client: httpx.AsyncClient, checker: ScriptedChecker):
    review_id, place_id, _ = await posted_review(client, "Quiet beach, friendly guards")
    checker.after_reports_approves()

    await hidden_by_reports(client, review_id)

    assert await public_review_ids(client, place_id) == [review_id]


async def test_a_reported_review_the_check_rejects_is_rejected_and_its_author_told_why(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, place_id, author = await posted_review(client, "Buy cheap watches at my stall")
    checker.after_reports_rejects("Advertising")

    await hidden_by_reports(client, review_id)

    mine = await data(client, "{ myReviews { id moderationStatus } }", token=author)
    assert {"id": review_id, "moderationStatus": "REJECTED"} in mine["myReviews"]
    d = await data(client, "{ notifications { reviewId kind reason } }", token=author)
    assert {"reviewId": review_id, "kind": "REVIEW_REJECTED", "reason": "Advertising"} in d["notifications"]


async def test_a_review_the_check_restored_once_waits_for_a_moderator_when_reported_again(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, place_id, _ = await posted_review(client, "Quiet beach, friendly guards")
    checker.after_reports_approves()
    await hidden_by_reports(client, review_id)

    await hidden_by_reports(client, review_id)

    assert await public_review_ids(client, place_id) == []
    assert len(checker.after_reports_given) == 1  # not asked again: brigading can't make it flap


async def test_a_reported_review_the_check_is_unsure_about_waits_for_a_moderator_with_its_reason(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, _, _ = await posted_review(client, "The guide at the north gate overcharged us")
    checker.after_reports_unsure("Can't tell if this names a real person")

    await hidden_by_reports(client, review_id, reasons=("ABUSIVE", "PERSONAL_INFO", "ABUSIVE"))

    assert checker.after_reports_given == [["ABUSIVE", "PERSONAL_INFO", "ABUSIVE"]]
    assert await queued_review_verdicts(client, await sign_up_moderator(client), review_id) == [
        {"stage": "AFTER_REPORTS", "outcome": "NEEDS_REVIEW", "reason": "Can't tell if this names a real person"}
    ]


async def test_a_reported_review_accusing_a_named_person_is_never_restored_by_the_check(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    review_id, place_id, _ = await posted_review(client, "Lovely lodge")
    checker.after_reports_approves(accuses_named_person=True)

    await hidden_by_reports(client, review_id)

    assert await public_review_ids(client, place_id) == []


async def test_a_reported_review_waits_for_a_moderator_when_the_check_is_unavailable_and_that_is_logged(
    client: httpx.AsyncClient, checker: ScriptedChecker, caplog
):
    import logging

    review_id, _, _ = await posted_review(client, "Quiet beach, friendly guards")
    checker.after_reports_fails()
    caplog.set_level(logging.WARNING)

    await hidden_by_reports(client, review_id)

    assert await queued_review_verdicts(client, await sign_up_moderator(client), review_id) == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(review_id in w and "scripted outage" in w for w in warnings), warnings


async def test_a_reported_review_without_text_waits_for_a_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=1)  # only ratings: nothing to read
    checker.after_reports_approves()

    await hidden_by_reports(client, review_id)

    assert await public_review_ids(client, place_id) == []
    assert checker.after_reports_given == []


async def photo_hidden_by_reports(client: httpx.AsyncClient, photo_id: str, reasons=("EXPLICIT", "SPAM", "EXPLICIT")):
    """Three users Report a Photo, which hides it."""
    from tests.test_photo_reports import report_photo

    for reason in reasons:
        assert not (await report_photo(client, await sign_up(client), photo_id, reason)).get("errors")


async def test_a_reported_photo_the_check_finds_fine_is_restored_with_its_files_public(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_photo_reports import fetch_status, gallery_ids, published_photo

    photo, place_id, _ = await published_photo(client)
    checker.after_reports_approves()

    await photo_hidden_by_reports(client, photo["id"])

    assert photo["id"] in await gallery_ids(client, place_id)
    assert await fetch_status(photo["url"]) == 200


async def test_a_reported_photo_the_check_rejects_is_rejected_and_its_author_told_why(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_photo_reports import published_photo

    photo, _, author = await published_photo(client)
    checker.after_reports_rejects("Nudity")

    await photo_hidden_by_reports(client, photo["id"])

    d = await data(client, "{ notifications { photoId kind reason } }", token=author)
    assert {"photoId": photo["id"], "kind": "PHOTO_REJECTED", "reason": "Nudity"} in d["notifications"]


async def test_a_photo_the_check_restored_once_waits_for_a_moderator_when_reported_again(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_photo_reports import gallery_ids, published_photo

    photo, place_id, _ = await published_photo(client)
    checker.after_reports_approves()
    await photo_hidden_by_reports(client, photo["id"])

    await photo_hidden_by_reports(client, photo["id"])

    assert photo["id"] not in await gallery_ids(client, place_id)
    assert len(checker.after_reports_given) == 1


async def test_a_reported_photo_the_check_is_unsure_about_waits_for_a_moderator_with_its_reason(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    from tests.test_photo_reports import published_photo

    photo, _, _ = await published_photo(client)
    checker.after_reports_unsure("A face is visible; can't tell if it's private")

    await photo_hidden_by_reports(client, photo["id"], reasons=("PERSONAL_INFO", "PERSONAL_INFO", "OTHER"))

    assert checker.after_reports_given == [["PERSONAL_INFO", "PERSONAL_INFO", "OTHER"]]
    assert await queued_photo_verdicts(client, await sign_up_moderator(client), photo["id"]) == [
        {"stage": "AFTER_REPORTS", "outcome": "NEEDS_REVIEW", "reason": "A face is visible; can't tell if it's private"}
    ]


async def test_a_reported_photo_waits_for_a_moderator_when_the_check_is_unavailable_and_that_is_logged(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, caplog
):
    import logging

    from tests.test_photo_reports import published_photo

    photo, _, _ = await published_photo(client)
    checker.after_reports_fails()
    caplog.set_level(logging.WARNING)

    await photo_hidden_by_reports(client, photo["id"])

    assert await queued_photo_verdicts(client, await sign_up_moderator(client), photo["id"]) == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(photo["id"] in w and "scripted outage" in w for w in warnings), warnings


async def test_running_the_look_again_neither_asks_the_check_twice_nor_keeps_a_second_verdict(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from src.worker import look_after_reports

    review_id, _, _ = await posted_review(client, "The guide at the north gate overcharged us")
    checker.after_reports_unsure("Can't tell")
    await hidden_by_reports(client, review_id)

    await look_after_reports(review_id)  # e.g. the job was delivered twice

    assert len(checker.after_reports_given) == 1
    assert len(await queued_review_verdicts(client, await sign_up_moderator(client), review_id) or []) == 1


async def test_a_look_overtaken_by_a_later_round_of_reports_does_not_restore_the_review(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    from tests.test_moderator_queue import moderate_review

    review_id, place_id, _ = await posted_review(client, "Quiet beach, friendly guards")
    moderator = await sign_up_moderator(client)
    checker.after_reports_approves()  # what the first, slow look will say

    async def meanwhile():
        # While the first look thinks, a Moderator restores the Review and three new Reports hide it again;
        # the second look can't be had, so it waits for a Moderator.
        assert not (await moderate_review(client, moderator, review_id, "APPROVE")).get("errors")
        checker.after_reports_fails()
        await hidden_by_reports(client, review_id, reasons=("ABUSIVE", "ABUSIVE", "ABUSIVE"))

    checker.while_looking = meanwhile

    await hidden_by_reports(client, review_id)

    assert await public_review_ids(client, place_id) == []
    assert await queued_review_verdicts(client, moderator, review_id) == []


async def test_a_reported_photo_whose_files_are_missing_waits_for_a_moderator_and_that_is_logged(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage, caplog
):
    import logging
    import os

    from tests.test_photo_reports import published_photo

    photo, _, _ = await published_photo(client)
    for key in (f"photos/{photo['id']}", f"thumbnails/{photo['id']}"):
        storage.delete_object(Bucket=os.environ["PHOTO_PUBLIC_BUCKET"], Key=key)  # lost by storage
    checker.after_reports_approves()
    caplog.set_level(logging.WARNING)

    await photo_hidden_by_reports(client, photo["id"])

    assert checker.after_reports_given == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(photo["id"] in w and "a Moderator decides" in w for w in warnings), warnings


async def test_when_a_second_model_looks_after_reports_both_verdicts_are_kept_and_the_last_decides(
    client: httpx.AsyncClient, checker: ScriptedChecker
):
    # docs/adr/0006: every verdict of a look after Reports is kept; 0007: a second model looks if the first is unsure.
    review_id, _, author = await posted_review(client, "Best rates at Sunny Lodge, book now")
    checker.after_reports_looks_twice(("NEEDS_REVIEW", "Can't tell if it is an ad"), ("REJECTED", "Advertising"))

    await hidden_by_reports(client, review_id)

    mine = await data(client, "{ myReviews { id moderationStatus } }", token=author)
    assert {"id": review_id, "moderationStatus": "REJECTED"} in mine["myReviews"]
    moderator = await sign_up_moderator(client)
    from tests.test_overturn_rejections import rejected_review

    found = await rejected_review(client, moderator, review_id)
    assert found is not None
    assert found["checkVerdicts"] == [
        {"stage": "AFTER_REPORTS", "outcome": "NEEDS_REVIEW", "reason": "Can't tell if it is an ad"},
        {"stage": "SECOND_OPINION", "outcome": "REJECTED", "reason": "Advertising"},
    ]


async def test_both_looks_at_a_reported_photo_are_kept_for_the_moderator(
    client: httpx.AsyncClient, checker: ScriptedChecker, storage
):
    # Regression guard (mutation-verified): the Photo's look stores its verdicts apart from the Review's.
    from tests.test_photo_reports import published_photo

    photo, _, _ = await published_photo(client)
    checker.after_reports_looks_twice(("NEEDS_REVIEW", "Too dark to tell"), ("NEEDS_REVIEW", "Still too dark"))

    await photo_hidden_by_reports(client, photo["id"])

    assert await queued_photo_verdicts(client, await sign_up_moderator(client), photo["id"]) == [
        {"stage": "AFTER_REPORTS", "outcome": "NEEDS_REVIEW", "reason": "Too dark to tell"},
        {"stage": "SECOND_OPINION", "outcome": "NEEDS_REVIEW", "reason": "Still too dark"},
    ]
