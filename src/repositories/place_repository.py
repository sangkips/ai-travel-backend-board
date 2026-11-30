"""Place repository – all DB access for the places table.

Nearby search uses PostGIS ``ST_DWithin`` with a geography cast so the
radius is specified in metres and the index is used correctly.
"""

import uuid
from datetime import date, timedelta
from typing import Any

from geoalchemy2 import Geography
from geoalchemy2.functions import ST_DWithin
from sqlalchemy import and_, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.aspects import ASPECT_COLUMNS
from src.models.enums import TourismType
from src.models.places import Place
from src.schemas.places import MIN_ASPECT_RATINGS

# Visits older than this stop deciding a place's Aspect averages and Safety Label.
RATING_WINDOW = timedelta(days=365)


class PlaceRepository:
    """Data-access layer for Place records."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, place: Place) -> Place:
        """Persist a new place and return it with DB-generated fields."""
        self.db.add(place)
        await self.db.commit()
        await self.db.refresh(place)
        return place

    async def get_by_id(self, place_id: uuid.UUID) -> Place | None:
        """Return a place by primary key, or None."""
        result = await self.db.execute(select(Place).where(Place.id == place_id))
        return result.scalar_one_or_none()

    async def get_by_creator(self, user_id: uuid.UUID) -> list[Place]:
        """Return all places added by a specific user."""
        result = await self.db.execute(
            select(Place).where(Place.created_by_id == user_id).order_by(Place.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_by_ids(self, place_ids: list[uuid.UUID]) -> list[Place]:
        """Return the places with these ids (missing ids are simply absent)."""
        result = await self.db.execute(select(Place).where(Place.id.in_(place_ids)))
        return list(result.scalars().all())

    async def get_children_of(self, parent_place_ids: list[uuid.UUID]) -> list[Place]:
        """Return the Places sitting directly inside any of these places, by name."""
        result = await self.db.execute(
            select(Place).where(Place.parent_place_id.in_(parent_place_ids)).order_by(Place.name, Place.id)
        )
        return list(result.scalars().all())

    async def lock_place_tree(self) -> None:
        """Serialise moves between Parent Places until the current transaction ends.

        Checking a move for cycles and applying it are separate statements, so
        two opposite moves (A into B, B into A) could both pass the check. The
        lock is released when ``set_parent`` commits or the session closes.
        """
        await self.db.execute(select(func.pg_advisory_xact_lock(func.hashtext("place_tree"))))

    async def release_place_tree(self) -> None:
        """Release the place-tree lock early by ending the transaction without changes."""
        await self.db.rollback()

    async def get_ancestor_ids(self, place_id: uuid.UUID) -> set[uuid.UUID]:
        """Return the ids of every Place that ``place_id`` sits inside, at any depth."""
        chain = (
            select(Place.parent_place_id.label("id"))
            .where(Place.id == place_id, Place.parent_place_id.is_not(None))
            .cte("ancestors", recursive=True)
        )
        chain = chain.union(
            select(Place.parent_place_id).where(Place.id == chain.c.id, Place.parent_place_id.is_not(None))
        )
        result = await self.db.execute(select(chain.c.id))
        return set(result.scalars().all())

    async def set_parent(self, place_id: uuid.UUID, parent_place_id: uuid.UUID | None) -> None:
        """Move a place into another place, or out to the top level when None."""
        await self.db.execute(update(Place).where(Place.id == place_id).values(parent_place_id=parent_place_id))
        await self.db.commit()

    async def get_nearby(
        self,
        lat: float,
        lng: float,
        radius_km: float = 10.0,
        min_safety_score: float | None = None,
        tourism_type: TourismType | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return places within radius_km of (lat, lng) ordered by distance.

        Uses PostGIS ST_DWithin on geography so the radius is in metres and
        the spatial index fires correctly.

        Returns a list of dicts with all place columns plus ``distance_km``.
        """
        point = func.ST_MakePoint(lng, lat)
        # Cast to geography so the comparison is in metres and the index fires.
        place_geo = cast(Place.location, Geography)
        query_geo = cast(func.ST_SetSRID(point, 4326), Geography)

        stmt = (
            select(
                Place,
                func.ST_Distance(place_geo, query_geo).label("distance_m"),
            )
            .where(ST_DWithin(place_geo, query_geo, radius_km * 1000))
            .order_by("distance_m")
            .limit(limit)
            .offset(offset)
        )

        if min_safety_score is not None:
            # Unrated places have no Safety verdict yet, whatever their raw average.
            stmt = stmt.where(
                Place.average_safety_score >= min_safety_score,
                Place.safety_rating_count >= MIN_ASPECT_RATINGS,
            )

        if tourism_type is not None:
            stmt = stmt.where(Place.dominant_tourism_type == tourism_type)

        rows = await self.db.execute(stmt)
        results = []
        for place, distance_m in rows:
            results.append({"place": place, "distance_km": round(distance_m / 1000, 2)})
        return results

    async def refresh_aggregates(self, place_id: uuid.UUID) -> None:
        """Recompute and persist denormalised aggregate columns for a place.

        Called after every new review. Every Aspect is counted by the same
        rules (see ``_counted_ratings``); totals and tourism type use history.
        """
        from src.models.reviews import Review  # local import avoids circular dep

        aspect_values = await self._counted_ratings(place_id)

        history = (
            await self.db.execute(
                select(
                    func.count(Review.id).label("total"),
                    func.max(Review.created_at).label("last_at"),
                ).where(Review.place_id == place_id)
            )
        ).one()

        # Dominant tourism type: the most frequently used category
        mode_result = await self.db.execute(
            select(Review.tourism_type)
            .where(Review.place_id == place_id)
            .group_by(Review.tourism_type)
            .order_by(func.count(Review.id).desc())
            .limit(1)
        )
        dominant = mode_result.scalar_one_or_none()

        await self.db.execute(
            update(Place)
            .where(Place.id == place_id)
            .values(
                **aspect_values,
                total_reviews=int(history.total or 0),
                last_review_at=history.last_at,
                dominant_tourism_type=dominant,
            )
        )
        await self.db.commit()

    async def _counted_ratings(self, place_id: uuid.UUID) -> dict[str, float | int]:
        """Return every Aspect's average and counted-ratings columns for a place, in one query.

        Per Aspect, only each user's latest rating of it counts, so repeat
        visits don't multiply one opinion and skipping the Aspect on a later
        visit keeps the earlier rating (reviews whose author was deleted each
        count as their own voice). Of those, only visits within
        ``RATING_WINDOW`` count, unless there are fewer than
        ``MIN_ASPECT_RATINGS``; then all do.
        """
        from src.models.reviews import Review  # local import avoids circular dep

        voice = func.coalesce(Review.author_id, Review.id)
        per_aspect = []
        for aspect, columns in ASPECT_COLUMNS.items():
            rating = getattr(Review, columns.review_rating)
            per_aspect += [
                rating.label(f"{aspect}_rating"),
                func.row_number()
                .over(
                    partition_by=voice,
                    # Reviews that rated this Aspect sort first, newest visit first.
                    order_by=(rating.is_(None), Review.visited_on.desc(), Review.created_at.desc(), Review.id.desc()),
                )
                .label(f"{aspect}_rank"),
            ]
        reviews = select(Review.visited_on, *per_aspect).where(Review.place_id == place_id).subquery()
        is_recent = reviews.c.visited_on >= date.today() - RATING_WINDOW

        totals = []
        for aspect in ASPECT_COLUMNS:
            rating = reviews.c[f"{aspect}_rating"]
            counted = and_(reviews.c[f"{aspect}_rank"] == 1, rating.is_not(None))
            totals += [
                func.avg(rating).filter(counted).label(f"{aspect}_all_avg"),
                func.count().filter(counted).label(f"{aspect}_all_count"),
                func.avg(rating).filter(counted, is_recent).label(f"{aspect}_recent_avg"),
                func.count().filter(counted, is_recent).label(f"{aspect}_recent_count"),
            ]
        row = (await self.db.execute(select(*totals))).one()._mapping

        values: dict[str, float | int] = {}
        for aspect, columns in ASPECT_COLUMNS.items():
            scope = "recent" if row[f"{aspect}_recent_count"] >= MIN_ASPECT_RATINGS else "all"
            values[columns.place_average] = float(row[f"{aspect}_{scope}_avg"] or 0)
            values[columns.place_rating_count] = int(row[f"{aspect}_{scope}_count"] or 0)
        return values
