"""Moderation service – runs the Automated Check on Reviews and publishes approved ones.

Flow (docs/adr/0002): a Review is created PENDING. A Review without text has
nothing to screen and is approved at once; otherwise the worker runs
``check_review``. Approval is the moment a Review starts to count: place
aggregates are refreshed, the Discoverer is notified, and live events fire.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from src.models.enums import CheckStage, ModerationStatus, NotificationKind
from src.models.notifications import Notification
from src.models.reviews import Review
from src.moderation.checker import CheckUnavailableError, ContentChecker, Verdict
from src.repositories.events_repository import EventsRepository
from src.repositories.notification_repository import NotificationRepository
from src.repositories.place_repository import PlaceRepository
from src.repositories.review_repository import ReviewRepository
from src.schemas.places import compute_safety_label
from src.schemas.reviews import ReviewOut

if TYPE_CHECKING:
    from src.services.photo_service import PhotoService

logger = logging.getLogger(__name__)

# A Moderator may overturn a Rejection by the Automated Check for this long (docs/adr/0006).
OVERTURN_WITHIN = timedelta(days=30)
# After this long without a successful check, a Moderator takes over.
GIVE_UP_AFTER = timedelta(hours=24)
# Wait before retry N (1-based); the last gap repeats.
RETRY_GAPS = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2)]
# How long a running check holds a review or Photo: longer than its two stages (ModelChecker's stage_seconds each).
CHECK_LEASE = timedelta(minutes=5)
GAVE_UP_REASON = "The Automated Check was unavailable for 24 hours"


ACCUSATION_REASON = "Accuses a named private person of wrongdoing: a Moderator decides"


def accusations_to_a_moderator(verdict: Verdict) -> Verdict:
    """The check never approves text accusing a named private person: it Needs Review instead (docs/adr/0006)."""
    if verdict.accuses_named_person and verdict.outcome is ModerationStatus.APPROVED:
        return Verdict(ModerationStatus.NEEDS_REVIEW, ACCUSATION_REASON, accuses_named_person=True)
    return verdict


def next_attempt_at(submitted_at: datetime, attempts: int, now: datetime) -> datetime | None:
    """When to retry after the ``attempts``-th failed check, or None once a Moderator should take over."""
    if now - submitted_at >= GIVE_UP_AFTER:
        return None
    return now + RETRY_GAPS[min(attempts, len(RETRY_GAPS)) - 1]


class ModerationService:
    """Moves Reviews through Moderation Status and applies the side-effects of approval."""

    def __init__(
        self,
        review_repo: ReviewRepository,
        place_repo: PlaceRepository,
        notification_repo: NotificationRepository,
        events: EventsRepository | None = None,
        checker: ContentChecker | None = None,
        review_photos: "PhotoService | None" = None,
    ) -> None:
        self._review_photos = review_photos  # a Review's Photos follow it in and out of public view
        self._reviews = review_repo
        self._places = place_repo
        self._notifications = notification_repo
        self._events = events or EventsRepository(None)
        self._checker = checker

    async def check_review(self, review_id: uuid.UUID, now: datetime) -> None:
        """Run the Automated Check on a Pending Review; no-op if it isn't Pending or another check holds it.

        If the check fails for any reason the Review stays Pending with a
        retry scheduled, until ``GIVE_UP_AFTER`` has passed; then it Needs Review.
        """
        review = await self._reviews.claim_for_check(review_id, now, CHECK_LEASE)
        if review is None:
            return
        try:
            await self._decide(review, now)
        except Exception as exc:  # noqa: BLE001 -- any failure is retried; the 24h hand-off bounds it
            if isinstance(exc, CheckUnavailableError):  # retried; logged so a bad setting doesn't fail in silence
                logger.warning("Automated Check unavailable for review %s, will retry: %s", review_id, exc)
            else:
                logger.exception("Automated Check failed unexpectedly for review %s", review_id)
            await self._reviews.rollback()  # undo any half-applied verdict
            failed = await self._reviews.get_by_id(review_id)
            if failed is not None and failed.moderation_status is ModerationStatus.PENDING:
                await self._record_failure(failed, now)

    async def _decide(self, review: Review, now: datetime) -> None:
        """Screen a claimed review (if it has text) and apply the verdict."""
        if not review.text:
            await self.approve(review)
            return
        assert self._checker is not None, "checking text needs a ContentChecker"
        first = accusations_to_a_moderator(await self._checker.check(review.text))
        kept = [] if first.outcome is ModerationStatus.APPROVED else [(CheckStage.FIRST_CHECK, first)]
        verdict = first
        if first.outcome is ModerationStatus.NEEDS_REVIEW and not first.accuses_named_person:  # docs/adr/0006
            verdict = accusations_to_a_moderator(await self._checker.second_opinion(review.text, first))
            kept.append((CheckStage.SECOND_OPINION, verdict))
        # A check that outlived its lease may have been overtaken by another, or a Moderator: decide only once.
        current = await self._reviews.get_for_update(review.id)
        if current is None or current.moderation_status is not ModerationStatus.PENDING:
            await self._reviews.rollback()
            return
        for stage, given in kept:  # kept for Moderators, committed with the decision
            await self._reviews.add_check_verdict(review, stage, given)
        if verdict.outcome is ModerationStatus.APPROVED:
            await self.approve(review)
        elif verdict.outcome is ModerationStatus.REJECTED:
            await self.reject(review, verdict.reason, by_check_at=now)  # a Moderator may overturn it for a while
        else:
            await self._reviews.set_moderation(review, verdict.outcome, verdict.reason)

    async def _record_failure(self, review: Review, now: datetime) -> None:
        """Schedule the next attempt, or hand the review to a Moderator after ``GIVE_UP_AFTER``."""
        retry_at = next_attempt_at(review.created_at, review.check_attempts + 1, now)
        if retry_at is None:
            gave_up = Verdict(ModerationStatus.NEEDS_REVIEW, GAVE_UP_REASON)
            await self._reviews.add_check_verdict(review, CheckStage.FIRST_CHECK, gave_up)
            await self._reviews.set_moderation(review, gave_up.outcome, gave_up.reason)
            return
        await self._reviews.schedule_retry(review, review.check_attempts + 1, retry_at)

    async def approve(self, review: Review) -> None:
        """Publish a Review: it now counts, its Discoverer is told, and watchers get events.

        The status, the place's ratings, and the Discoverer's notification are
        saved in one transaction, so a crash can't leave an Approved review
        that never counted; live events go out after it commits.
        """
        place = await self._places.get_by_id(review.place_id)
        if place is None:
            return
        old_label = compute_safety_label(place.average_safety_score, place.safety_rating_count)
        discoverer_id = place.created_by_id
        first_time = review.first_approved_at is None  # a restored Review was announced already

        if first_time:
            review.first_approved_at = datetime.utcnow()
        await self._reviews.set_moderation(review, ModerationStatus.APPROVED, None, commit=False)
        await self._places.refresh_aggregates([place.id], commit=False)
        if self._review_photos is not None:
            await self._review_photos.mark_review_files_due(review.id)
        if first_time and discoverer_id and discoverer_id != review.author_id:
            await self._notifications.create(
                Notification(user_id=discoverer_id, place_id=place.id, review_id=review.id), commit=False
            )
        await self._reviews.commit()
        await self._sync_photo_files(review)

        await self._publish_events(review, discoverer_id if first_time else None, old_label)

    async def hide(self, review: Review, reason: str) -> None:
        """Take a published Review down until a Moderator decides: it Needs Review and stops counting.

        The caller holds the Review's row lock; this commits and then alerts the Place's watchers if its
        Safety Label changed.
        """
        place = await self._places.get_by_id(review.place_id)
        old_label = compute_safety_label(place.average_safety_score, place.safety_rating_count) if place else None
        await self._reviews.set_moderation(review, ModerationStatus.NEEDS_REVIEW, reason, commit=False)
        await self._places.refresh_aggregates([review.place_id], commit=False)
        if self._review_photos is not None:
            await self._review_photos.mark_review_files_due(review.id)
        await self._reviews.commit()
        await self._sync_photo_files(review)
        await self._publish_events(review, None, old_label)

    async def reject(self, review: Review, reason: str | None, by_check_at: datetime | None = None) -> None:
        """Hide a Review and tell its author why (status and notification in one transaction).

        Its Photos are Rejected with it (no notification of their own) and their files deleted, unless the
        Automated Check Rejected it (``by_check_at``): then its Approved Photos' files are kept privately, to
        come back if a Moderator overturns that within 30 days (docs/adr/0006).
        """
        await self._reviews.set_moderation(
            review, ModerationStatus.REJECTED, reason, commit=False, by_check_at=by_check_at
        )
        never_cleaned = (
            await self._review_photos.reject_review_photos(review.id, by_check_at) if self._review_photos else []
        )
        if review.author_id is not None:
            await self._notifications.create(
                Notification(
                    user_id=review.author_id,
                    place_id=review.place_id,
                    review_id=review.id,
                    kind=NotificationKind.REVIEW_REJECTED,
                    reason=reason,
                ),
                commit=False,
            )
        await self._reviews.commit()
        await self._sync_photo_files(review)
        if self._review_photos is not None:
            await self._review_photos.delete_originals(never_cleaned)

    async def _sync_photo_files(self, review: Review) -> None:
        """After a decision commits, move the Review's Photos' files to match (failures wait for the sweeper)."""
        if self._review_photos is not None:
            await self._review_photos.sync_files(review_id=review.id)

    async def _publish_events(self, review: Review, discoverer_id: uuid.UUID | None, old_label) -> None:
        """Emit live events for GraphQL subscriptions (best-effort; see EventsRepository)."""
        if discoverer_id and discoverer_id != review.author_id:
            await self._events.review_approved(discoverer_id, ReviewOut.from_review(review))

        updated = await self._places.get_by_id(review.place_id)
        if updated is None:
            return
        if compute_safety_label(updated.average_safety_score, updated.safety_rating_count) != old_label:
            from src.services.place_service import PlaceService  # local import avoids circular dep

            await self._events.safety_label_changed(PlaceService(self._places)._to_place_out(updated))

    async def due_for_check(self, now: datetime, limit: int = 100) -> list[uuid.UUID]:
        """Return Pending Reviews whose check is due (never queued, or retry time reached)."""
        return await self._reviews.get_pending_due(now, limit)
