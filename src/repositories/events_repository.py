"""Events repository – publishes live events for GraphQL subscriptions over Valkey.

Publishing is best-effort: a Valkey failure is logged, never raised, so it
can't undo or fail the work (an approval, a nightly refresh) that caused it.
"""

import logging
import uuid

import redis.asyncio as redis

from src.events import place_security_channel, publish, review_added_channel
from src.schemas.places import PlaceOut
from src.schemas.reviews import ReviewOut

logger = logging.getLogger(__name__)


class EventsRepository:
    """Sends live events; does nothing without a Valkey client."""

    def __init__(self, valkey: redis.Redis | None) -> None:
        self._valkey = valkey

    async def review_approved(self, discoverer_id: uuid.UUID, review: ReviewOut) -> None:
        """Tell a Discoverer a review of their place was approved."""
        await self._send(review_added_channel(discoverer_id), review.model_dump(mode="json"))

    async def safety_label_changed(self, place: PlaceOut) -> None:
        """Tell a place's watchers its Safety Label changed."""
        await self._send(place_security_channel(place.id), place.model_dump(mode="json"))

    async def _send(self, channel: str, payload: dict) -> None:
        if self._valkey is None:
            return
        try:
            await publish(self._valkey, channel, payload)
        except Exception:  # noqa: BLE001 -- best-effort by design
            logger.exception("Could not publish live event on %s", channel)
