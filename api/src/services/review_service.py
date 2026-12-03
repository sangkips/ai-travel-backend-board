"""Review service – submitting and listing Reviews.

Flow for create_review (docs/adr/0002):
  1. Insert the Review as PENDING.
  2. No text → nothing to screen: approve it now (see ModerationService.approve).
  3. Text → queue the Automated Check on the worker; the Review stays Pending
     (in tests the in-memory broker runs the check before this returns).
"""

import asyncio
import logging
import uuid
from datetime import date, datetime, timedelta

import redis.asyncio as redis

from src.models.enums import UserRole
from src.models.reviews import Review
from src.repositories.events_repository import EventsRepository
from src.repositories.notification_repository import NotificationRepository
from src.repositories.place_repository import PlaceRepository
from src.repositories.review_repository import ReviewRepository
from src.schemas.reviews import CreateReviewInput, ReviewOut
from src.services.moderation_service import ModerationService

logger = logging.getLogger(__name__)

# Queueing must not hang the request (the broker's socket has no read timeout, for the worker's sake).
QUEUE_TIMEOUT_SECONDS = 2

# If the queued check hasn't run by then, the sweeper re-queues it.
CHECK_GRACE_PERIOD = timedelta(minutes=2)


class ReviewService:
    """Handles review creation and listing."""

    def __init__(
        self,
        review_repo: ReviewRepository,
        place_repo: PlaceRepository,
        notification_repo: NotificationRepository,
        valkey: redis.Redis | None = None,
    ) -> None:
        self._reviews = review_repo
        self._places = place_repo
        # Approval side-effects (aggregates, Discoverer notification, live
        # events) belong to moderation; valkey is optional so events are best-effort.
        self._moderation = ModerationService(review_repo, place_repo, notification_repo, EventsRepository(valkey))

    async def create_review(
        self,
        data: CreateReviewInput,
        author_id: uuid.UUID,
        author_role: str,
    ) -> ReviewOut:
        """Submit a Review for moderation and return it with its current Moderation Status.

        Raises ValueError if the place does not exist.
        """
        if await self._places.get_by_id(data.place_id) is None:
            raise ValueError(f"Place {data.place_id} not found")

        review = await self._reviews.create(
            Review(
                place_id=data.place_id,
                author_id=author_id,
                role_at_time=UserRole(author_role),
                safety_score=data.safety_score,
                tourism_type=data.tourism_type,
                text=data.text,
                visited_on=data.visited_on or date.today(),
                food_rating=data.food_rating,
                cleanliness_rating=data.cleanliness_rating,
                value_rating=data.value_rating,
                accessibility_rating=data.accessibility_rating,
                transport_rating=data.transport_rating,
                next_check_at=datetime.utcnow() + CHECK_GRACE_PERIOD,
            )
        )
        if not review.text:
            await self._moderation.approve(review)
        else:
            from src.worker import check_review  # local import: the worker imports services

            try:
                await asyncio.wait_for(check_review.kiq(str(review.id)), QUEUE_TIMEOUT_SECONDS)
            except Exception:  # noqa: BLE001 -- the review is saved; the sweeper queues it after the grace period
                logger.exception("Could not queue the Automated Check for review %s", review.id)
            review = await self._reviews.refresh(review)
        return ReviewOut.from_review(review)

    async def get_place_reviews(
        self,
        place_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
        viewer_id: uuid.UUID | None = None,
    ) -> list[ReviewOut]:
        """Return a place's Approved reviews, plus the viewer's own in any status."""
        reviews = await self._reviews.get_by_place(place_id, limit=limit, offset=offset, viewer_id=viewer_id)
        return [ReviewOut.from_review(r) for r in reviews]

    async def get_my_reviews(
        self, author_id: uuid.UUID, approved_only: bool = False, limit: int = 20
    ) -> list[ReviewOut]:
        """Return reviews written by the authenticated user, in any Moderation Status unless ``approved_only``."""
        reviews = await self._reviews.get_by_author(author_id, limit=limit, approved_only=approved_only)
        return [ReviewOut.from_review(r) for r in reviews]
