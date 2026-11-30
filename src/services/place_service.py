"""Place service – business logic for creating and querying places."""

import uuid
from typing import cast

from geoalchemy2.shape import from_shape
from shapely.geometry import Point

from src.models.places import Place
from src.repositories.place_repository import PlaceRepository
from src.schemas.places import (
    ChildSafetySummary,
    CreatePlaceInput,
    PlaceListItem,
    PlaceOut,
    compute_safety_label,
    summarise_aspects,
)


class PlaceService:
    """Handles place creation and spatial discovery queries."""

    def __init__(self, place_repo: PlaceRepository) -> None:
        self._places = place_repo

    async def create_place(self, data: CreatePlaceInput, created_by_id: uuid.UUID) -> PlaceOut:
        """Add a new place to the map, optionally inside a Parent Place.

        The PostGIS POINT is built from (lng, lat) per the WGS84 convention.
        Raises ValueError if the Parent Place does not exist.
        """
        if data.parent_place_id is not None and await self._places.get_by_id(data.parent_place_id) is None:
            raise ValueError("Parent place not found")
        geom = from_shape(Point(data.lng, data.lat), srid=4326)
        place = Place(
            name=data.name,
            kind=data.kind,
            parent_place_id=data.parent_place_id,
            location=geom,
            address=data.address,
            city=data.city,
            country=data.country,
            created_by_id=created_by_id,
        )
        place = await self._places.create(place)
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
        limit: int = 20,
        offset: int = 0,
        current_user_id: uuid.UUID | None = None,
    ) -> list[PlaceListItem]:
        """Return places within radius_km filtered by safety and tourism type."""
        from src.models.enums import TourismType  # local import avoids top-level dep

        tourism_enum = TourismType(tourism_type) if tourism_type else None
        rows = await self._places.get_nearby(
            lat=lat,
            lng=lng,
            radius_km=radius_km,
            min_safety_score=min_safety_score,
            tourism_type=tourism_enum,
            limit=limit,
            offset=offset,
        )
        return [self._to_list_item(row["place"], distance_km=row["distance_km"]) for row in rows]

    async def set_parent_place(
        self,
        place_id: uuid.UUID,
        parent_place_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> PlaceOut:
        """Move a place into a Parent Place, or to the top level when None.

        Only the place's Discoverer may move it (Moderators will too, later).
        Raises ValueError if either place is missing, the user isn't the
        Discoverer, or the move would put the place inside itself.
        """
        place = await self._places.get_by_id(place_id)
        if place is None:
            raise ValueError("Place not found")
        if place.created_by_id != user_id:
            raise ValueError("Only the place's Discoverer can move it")
        if parent_place_id is not None:
            if await self._places.get_by_id(parent_place_id) is None:
                raise ValueError("Parent place not found")
            if parent_place_id == place_id or place_id in await self._places.get_ancestor_ids(parent_place_id):
                raise ValueError("A place cannot end up inside itself")
        await self._places.set_parent(place_id, parent_place_id)
        moved = await self._places.get_by_id(place_id)
        assert moved is not None
        return self._to_place_out(moved, current_user_id=user_id)

    async def get_child_places(self, place_id: uuid.UUID) -> list[PlaceListItem]:
        """Return the Places sitting directly inside a place."""
        return [self._to_list_item(c) for c in await self._places.get_children(place_id)]

    async def get_child_safety_summary(self, place_id: uuid.UUID) -> ChildSafetySummary:
        """Count a place's Child Places by Safety Label (their ratings never roll up)."""
        summary = ChildSafetySummary()
        for child in await self.get_child_places(place_id):
            field = child.safety_label.value.lower()
            setattr(summary, field, getattr(summary, field) + 1)
        return summary

    async def get_my_places(self, user_id: uuid.UUID) -> list[PlaceListItem]:
        """Return all places added by the authenticated user."""
        places = await self._places.get_by_creator(user_id)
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
