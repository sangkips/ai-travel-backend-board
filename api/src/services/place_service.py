"""Place service – business logic for creating and querying places."""

import uuid
from collections.abc import Sequence
from datetime import date
from typing import cast

from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import Point, Polygon

from src.models.enums import Aspect, PlaceKind
from src.models.places import Place
from src.repositories.place_repository import PlaceNameTakenError, PlaceRepository
from src.repositories.user_repository import UserRepository
from src.schemas.places import (
    CreatePlaceInput,
    PlaceListItem,
    PlaceOut,
    compute_safety_label,
    summarise_aspects,
)
from src.services.moderator_service import is_moderator, require_moderator


class NameAlreadyUsedError(ValueError):
    """The user already added a Place with this name (ignoring case and spacing)."""


class PlaceService:
    """Handles place creation and spatial discovery queries."""

    def __init__(self, place_repo: PlaceRepository, user_repo: UserRepository | None = None) -> None:
        self._places = place_repo
        self._users = user_repo

    async def create_place(self, data: CreatePlaceInput, created_by_id: uuid.UUID) -> PlaceOut:
        """Add a new place to the map, optionally inside a Parent Place.

        The PostGIS POINT is built from (lng, lat) per the WGS84 convention.
        Raises ValueError if the Parent Place does not exist, or the user already added a Place with this name.
        """
        if data.parent_place_id is not None and await self._places.get_by_id(data.parent_place_id) is None:
            raise ValueError("Parent place not found")
        name = " ".join(data.name.split())  # "  Buffalo   Camp " is "Buffalo Camp"
        if not name:
            raise ValueError("A Place needs a name")
        geom = from_shape(Point(data.lng, data.lat), srid=4326)
        place = Place(
            name=name,
            kind=data.kind,
            parent_place_id=data.parent_place_id,
            location=geom,
            address=data.address,
            city=data.city,
            country=data.country,
            created_by_id=created_by_id,
        )
        try:
            place = await self._places.create(place)
        except PlaceNameTakenError:
            raise NameAlreadyUsedError(f'You\'ve already added a Place called "{name}"') from None
        return self._to_place_out(place, current_user_id=created_by_id)

    async def get_place(self, place_id: uuid.UUID, current_user_id: uuid.UUID | None = None) -> PlaceOut | None:
        """Return a single place by ID with full details."""
        place = await self._places.get_by_id(place_id)
        if place is None:
            return None
        return self._to_place_out(place, current_user_id=current_user_id)

    async def get_nearby(
        self,
        lat: float,
        lng: float,
        radius_km: float = 10.0,
        min_safety_score: float | None = None,
        tourism_type: str | None = None,
        aspect_minimums: Sequence[tuple[Aspect, float]] = (),
        kinds: Sequence[PlaceKind] = (),
        inside_place_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
        current_user_id: uuid.UUID | None = None,
    ) -> list[PlaceListItem]:
        """Return places within radius_km matching every filter given."""
        from src.models.enums import TourismType  # local import avoids top-level dep

        tourism_enum = TourismType(tourism_type) if tourism_type else None
        rows = await self._places.get_nearby(
            lat=lat,
            lng=lng,
            radius_km=radius_km,
            min_safety_score=min_safety_score,
            tourism_type=tourism_enum,
            aspect_minimums=aspect_minimums,
            kinds=kinds,
            inside_place_id=inside_place_id,
            limit=limit,
            offset=offset,
        )
        return [self._to_list_item(row["place"], distance_km=row["distance_km"]) for row in rows]

    async def possible_duplicates(
        self,
        name: str,
        lat: float,
        lng: float,
        parent_place_id: uuid.UUID | None,
    ) -> list[PlaceListItem]:
        """Existing Places that may be the one about to be added (see GLOSSARY.md: Possible Duplicate)."""
        places = await self._places.possible_duplicates(name, lat, lng, parent_place_id)
        return [self._to_list_item(p) for p in places]

    async def set_boundary(
        self, place_id: uuid.UUID, points: Sequence[tuple[float, float]] | None, user_id: uuid.UUID
    ) -> PlaceOut:
        """Set a Place's Boundary from (lat, lng) points (it closes itself), or remove it with None. Moderators only."""
        if self._users is None:
            raise RuntimeError("setting Boundaries needs a UserRepository")
        await require_moderator(self._users, user_id)
        place = await self._places.get_by_id(place_id)
        if place is None:
            raise ValueError("Place not found")
        boundary = None if points is None else from_shape(_area(points), srid=4326)
        await self._places.set_boundary(place_id, boundary)
        return self._to_place_out(place, current_user_id=user_id)

    async def suggested_parent_places(self, lat: float, lng: float) -> list[PlaceListItem]:
        """Places whose Boundary contains (lat, lng), innermost first (GLOSSARY.md: Boundary)."""
        return [self._to_list_item(p) for p in await self._places.enclosing_boundaries(lat, lng)]

    async def set_parent_place(
        self,
        place_id: uuid.UUID,
        parent_place_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> PlaceOut:
        """Move a place into a Parent Place, or to the top level when None.

        Only the place's Discoverer or a Moderator may move it.
        Raises ValueError if either place is missing, the user may not move it,
        or the move would put the place inside itself.
        """
        place = await self._places.get_by_id(place_id)
        if place is None:
            raise ValueError("Place not found")
        if place.created_by_id != user_id and not (self._users and await is_moderator(self._users, user_id)):
            raise ValueError("Only the place's Discoverer or a Moderator can move it")
        if parent_place_id is not None:
            await self._places.lock_place_tree()
            problem = None
            if await self._places.get_by_id(parent_place_id) is None:
                problem = "Parent place not found"
            elif parent_place_id == place_id or place_id in await self._places.get_ancestor_ids(parent_place_id):
                problem = "A place cannot end up inside itself"
            if problem:
                await self._places.release_place_tree()
                raise ValueError(problem)
        await self._places.set_parent(place_id, parent_place_id)
        moved = await self._places.get_by_id(place_id)
        assert moved is not None
        return self._to_place_out(moved, current_user_id=user_id)

    async def get_places(
        self, place_ids: list[uuid.UUID], current_user_id: uuid.UUID | None = None
    ) -> dict[uuid.UUID, PlaceOut]:
        """Return the places with these ids, keyed by id."""
        return {p.id: self._to_place_out(p, current_user_id) for p in await self._places.get_by_ids(place_ids)}

    async def boundaries(self, place_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[float, float]]]:
        """Each Place's Boundary as its (lat, lng) corners in order, without repeating the first; absent if none."""
        found = {}
        for place_id, boundary in (await self._places.boundaries_of(place_ids)).items():
            outline = cast(Polygon, to_shape(boundary))
            found[place_id] = [(lat, lng) for lng, lat in outline.exterior.coords[:-1]]
        return found

    async def get_children_of(
        self, parent_place_ids: list[uuid.UUID], current_user_id: uuid.UUID | None = None
    ) -> dict[uuid.UUID, list[PlaceOut]]:
        """Return the Places sitting directly inside each of these places, keyed by parent id."""
        children: dict[uuid.UUID, list[PlaceOut]] = {parent_id: [] for parent_id in parent_place_ids}
        for child in await self._places.get_children_of(parent_place_ids):
            assert child.parent_place_id is not None
            children[child.parent_place_id].append(self._to_place_out(child, current_user_id))
        return children

    async def ids_with_reviews(self, after: uuid.UUID | None, limit: int) -> list[uuid.UUID]:
        """Return ids of reviewed places in id order, for batched refreshes."""
        return await self._places.ids_with_reviews(after, limit)

    async def refresh_ratings(self, place_ids: list[uuid.UUID], today: date | None = None) -> list[PlaceOut]:
        """Recompute these places' ratings; return the ones whose Safety Label changed."""
        before = {
            p.id: compute_safety_label(p.average_safety_score, p.safety_rating_count)
            for p in await self._places.get_by_ids(place_ids)
        }
        await self._places.refresh_aggregates(place_ids, today)
        after = await self._places.get_by_ids(place_ids, fresh=True)
        return [
            self._to_place_out(p)
            for p in after
            if compute_safety_label(p.average_safety_score, p.safety_rating_count) != before.get(p.id)
        ]

    async def get_my_places(self, user_id: uuid.UUID, limit: int | None = None) -> list[PlaceListItem]:
        """Return the places added by the authenticated user, newest first (at most ``limit``, if given)."""
        places = await self._places.get_by_creator(user_id, limit=limit)
        return [self._to_list_item(p) for p in places]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_lat_lng(place: Place) -> tuple[float, float]:
        """Extract scalar lat/lng from the PostGIS geometry column."""
        from geoalchemy2.shape import to_shape

        pt = cast(Point, to_shape(place.location))
        return pt.y, pt.x  # WGS84: y=lat, x=lng

    def _to_list_item(self, place: Place, distance_km: float | None = None) -> PlaceListItem:
        lat, lng = self._extract_lat_lng(place)
        return PlaceListItem(
            id=place.id,
            name=place.name,
            kind=place.kind,
            lat=lat,
            lng=lng,
            city=place.city,
            country=place.country,
            average_safety_score=place.average_safety_score,
            safety_label=compute_safety_label(place.average_safety_score, place.safety_rating_count),
            total_reviews=place.total_reviews,
            aspects=summarise_aspects(place),
            parent_place_id=place.parent_place_id,
            dominant_tourism_type=place.dominant_tourism_type,
            distance_km=distance_km,
            created_at=place.created_at,
        )

    def _to_place_out(self, place: Place, current_user_id: uuid.UUID | None = None) -> PlaceOut:
        lat, lng = self._extract_lat_lng(place)
        return PlaceOut(
            id=place.id,
            name=place.name,
            kind=place.kind,
            lat=lat,
            lng=lng,
            address=place.address,
            city=place.city,
            country=place.country,
            average_safety_score=place.average_safety_score,
            safety_label=compute_safety_label(place.average_safety_score, place.safety_rating_count),
            total_reviews=place.total_reviews,
            aspects=summarise_aspects(place),
            parent_place_id=place.parent_place_id,
            dominant_tourism_type=place.dominant_tourism_type,
            distance_km=None,
            created_at=place.created_at,
            created_by_id=place.created_by_id,
            last_review_at=place.last_review_at,
            is_discovered_by_me=(current_user_id is not None and place.created_by_id == current_user_id),
        )


def _area(points: Sequence[tuple[float, float]]) -> Polygon:
    """A Boundary polygon from (lat, lng) points; raises ValueError unless it encloses a real area."""
    if any(not (-90 <= lat <= 90 and -180 <= lng <= 180) for lat, lng in points):
        raise ValueError("Boundary points need a latitude from -90 to 90 and a longitude from -180 to 180")
    points = [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]  # a corner given twice in a row
    outline = Polygon([(lng, lat) for lat, lng in points]) if len(points) >= 3 else None
    if outline is None or not outline.is_valid or outline.area == 0:
        raise ValueError("A Boundary needs at least 3 points, and its edges must not cross")
    return outline
