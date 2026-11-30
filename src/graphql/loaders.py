"""Per-request DataLoaders for nested place fields.

Each loader batches the keys requested in one tick into a single query, so
nested fields never cost one query per place. They run on the request's
session (a SerializedAsyncSession, safe for GraphQL's concurrent resolvers)
and don't cache, so fields resolved after a mutation see its changes.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.dataloader import DataLoader

from src.repositories.place_repository import PlaceRepository
from src.schemas.places import PlaceOut
from src.services.place_service import PlaceService


class PlaceLoaders:
    """Batch place lookups for one GraphQL request, as seen by ``current_user_id``."""

    def __init__(self, db: AsyncSession, current_user_id: uuid.UUID | None) -> None:
        self._service = PlaceService(PlaceRepository(db))
        self._current_user_id = current_user_id
        self.place: DataLoader[uuid.UUID, PlaceOut | None] = DataLoader(load_fn=self._load_places, cache=False)
        self.children: DataLoader[uuid.UUID, list[PlaceOut]] = DataLoader(load_fn=self._load_children, cache=False)

    async def _load_places(self, place_ids: list[uuid.UUID]) -> list[PlaceOut | None]:
        found = await self._service.get_places(place_ids, self._current_user_id)
        return [found.get(place_id) for place_id in place_ids]

    async def _load_children(self, parent_place_ids: list[uuid.UUID]) -> list[list[PlaceOut]]:
        found = await self._service.get_children_of(parent_place_ids, self._current_user_id)
        return [found[parent_id] for parent_id in parent_place_ids]
