"""Per-request DataLoaders for nested fields (a Place's, and a Review's Place, Photos and author).

Each loader batches the keys requested in one tick into a single query, so
nested fields never cost one query per place. They run on the request's
session (a SerializedAsyncSession, safe for GraphQL's concurrent resolvers)
and don't cache, so fields resolved after a mutation see its changes.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.dataloader import DataLoader

from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository
from src.repositories.place_repository import PlaceRepository
from src.repositories.review_repository import ReviewRepository
from src.repositories.user_repository import UserRepository
from src.schemas.photos import PhotoOut
from src.schemas.places import PlaceOut
from src.services.photo_service import PhotoService
from src.services.place_service import PlaceService
from src.services.user_service import UserService


class PlaceLoaders:
    """Batch one GraphQL request's nested lookups (Places, as seen by ``current_user_id``; Photos; authors)."""

    def __init__(self, db: AsyncSession, current_user_id: uuid.UUID | None) -> None:
        self._service = PlaceService(PlaceRepository(db))
        self._current_user_id = current_user_id
        self.place: DataLoader[uuid.UUID, PlaceOut | None] = DataLoader(load_fn=self._load_places, cache=False)
        self.children: DataLoader[uuid.UUID, list[PlaceOut]] = DataLoader(load_fn=self._load_children, cache=False)
        self.boundary: DataLoader[uuid.UUID, list[tuple[float, float]] | None] = DataLoader(
            load_fn=self._load_boundaries, cache=False
        )
        self._photos = PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository())
        # Keyed by (place id, page size): one query per page size asked for in the request.
        self.gallery: DataLoader[tuple[uuid.UUID, int], list[PhotoOut]] = DataLoader(
            load_fn=self._load_galleries, cache=False
        )
        self.cover: DataLoader[uuid.UUID, PhotoOut | None] = DataLoader(load_fn=self._load_covers, cache=False)
        self.review_photos: DataLoader[uuid.UUID, list[PhotoOut]] = DataLoader(
            load_fn=self._load_review_photos, cache=False
        )
        self._users = UserService(UserRepository(db))
        # The name a Review is signed with (first name, last initial); None once its author is deleted.
        self.author_name: DataLoader[uuid.UUID, str | None] = DataLoader(load_fn=self._load_author_names, cache=False)

    async def _load_places(self, place_ids: list[uuid.UUID]) -> list[PlaceOut | None]:
        found = await self._service.get_places(place_ids, self._current_user_id)
        return [found.get(place_id) for place_id in place_ids]

    async def _load_children(self, parent_place_ids: list[uuid.UUID]) -> list[list[PlaceOut]]:
        found = await self._service.get_children_of(parent_place_ids, self._current_user_id)
        return [found[parent_id] for parent_id in parent_place_ids]

    async def _load_boundaries(self, place_ids: list[uuid.UUID]) -> list[list[tuple[float, float]] | None]:
        found = await self._service.boundaries(place_ids)
        return [found.get(place_id) for place_id in place_ids]

    async def _load_galleries(self, keys: list[tuple[uuid.UUID, int]]) -> list[list[PhotoOut]]:
        found: dict[tuple[uuid.UUID, int], list[PhotoOut]] = {}
        for limit in {limit for _, limit in keys}:
            place_ids = [place_id for place_id, wanted in keys if wanted == limit]
            for place_id, photos in (await self._photos.galleries(place_ids, limit)).items():
                found[(place_id, limit)] = photos
        return [found[key] for key in keys]

    async def _load_review_photos(self, review_ids: list[uuid.UUID]) -> list[list[PhotoOut]]:
        found = await self._photos.on_reviews(review_ids, self._current_user_id)
        return [found[review_id] for review_id in review_ids]

    async def _load_author_names(self, user_ids: list[uuid.UUID]) -> list[str | None]:
        found = await self._users.signatures(user_ids)  # a user deleted since the Review was read: None
        return [found.get(user_id) for user_id in user_ids]

    async def _load_covers(self, place_ids: list[uuid.UUID]) -> list[PhotoOut | None]:
        found = await self._photos.covers(place_ids)
        return [found.get(place_id) for place_id in place_ids]
