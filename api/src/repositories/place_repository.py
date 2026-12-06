"""Place repository – all DB access for the places table.

Nearby search uses PostGIS ``ST_DWithin`` with a geography cast so the
radius is specified in metres and the index is used correctly.
"""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from geoalchemy2 import Geography
from geoalchemy2.functions import ST_DWithin
from sqlalchemy import Select, and_, cast, func, or_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.aspects import ASPECT_COLUMNS
from src.models.enums import Aspect, ModerationStatus, PlaceKind, TourismType
from src.models.places import Place
from src.schemas.places import MIN_ASPECT_RATINGS

# Possible Duplicates (GLOSSARY.md): a pin this close is probably the same Place.
DUPLICATE_RADIUS_M = 100
# pg_trgm similarity of lower-cased names (0..1); "Buffalo Camp" vs "Buffalo Camp Mara" is about 0.7.
DUPLICATE_NAME_SIMILARITY = 0.4
MAX_POSSIBLE_DUPLICATES = 10

# Visits older than this stop deciding a place's Aspect averages and Safety Label.
RATING_WINDOW = timedelta(days=365)


class PlaceNameTakenError(Exception):
    """The user already added a Place with this name (``uq_place_name_creator``)."""


class PlaceRepository:
    """Data-access layer for Place records."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, place: Place) -> Place:
        """Persist a new place and return it with DB-generated fields.

        Raises PlaceNameTakenError if its Discoverer already added a Place with this name.
        """
        self.db.add(place)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            # asyncpg's error (the cause of SQLAlchemy's) names the constraint, whatever the message language.
            if getattr(getattr(exc.orig, "__cause__", None), "constraint_name", None) == "uq_place_name_creator":
                raise PlaceNameTakenError(place.name) from None
            raise
        await self.db.refresh(place)
        return place

    async def get_by_id(self, place_id: uuid.UUID) -> Place | None:
        """Return a place by primary key, or None."""
        result = await self.db.execute(select(Place).where(Place.id == place_id))
        return result.scalar_one_or_none()

    async def get_by_creator(self, user_id: uuid.UUID, limit: int | None = None) -> list[Place]:
        """Return the places added by a specific user, newest first (at most ``limit``, if given)."""
        result = await self.db.execute(
            select(Place).where(Place.created_by_id == user_id).order_by(Place.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def get_by_ids(self, place_ids: list[uuid.UUID], fresh: bool = False) -> list[Place]:
        """Return the places with these ids (missing ids are simply absent).

        ``fresh`` reloads rows the session already holds, e.g. after a bulk update.
        """
        stmt = select(Place).where(Place.id.in_(place_ids))
        if fresh:
            stmt = stmt.execution_options(populate_existing=True)
        result = await self.db.execute(stmt)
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
        aspect_minimums: Sequence[tuple[Aspect, float]] = (),
        kinds: Sequence[PlaceKind] = (),
        inside_place_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return places within radius_km of (lat, lng) ordered by distance.

        Inside a Place (``inside_place_id``), if nothing matches within the radius at all, the radius is
        dropped: large Places reach far beyond any sensible radius. ``distance_km`` shows how far out.

        Uses PostGIS ST_DWithin on geography so the radius is in metres and
        the spatial index fires correctly.

        Returns a list of dicts with all place columns plus ``distance_km``.
        """
        point = func.ST_MakePoint(lng, lat)
        # Cast to geography so the comparison is in metres and the index fires.
        place_geo = cast(Place.location, Geography)
        query_geo = cast(func.ST_SetSRID(point, 4326), Geography)

        stmt = select(Place, func.ST_Distance(place_geo, query_geo).label("distance_m"))

        if min_safety_score is not None:
            # Unrated places have no Safety verdict yet, whatever their raw average.
            stmt = stmt.where(
                Place.average_safety_score >= min_safety_score,
                Place.safety_rating_count >= MIN_ASPECT_RATINGS,
            )

        if tourism_type is not None:
            stmt = stmt.where(Place.dominant_tourism_type == tourism_type)

        if kinds:
            stmt = stmt.where(Place.kind.in_(kinds))

        if inside_place_id is not None:
            stmt = stmt.where(Place.id.in_(_nested_in(inside_place_id)))

        for aspect, minimum in aspect_minimums:
            columns = ASPECT_COLUMNS[aspect]
            # An Unrated Aspect has no verdict yet, whatever its raw average.
            stmt = stmt.where(
                getattr(Place, columns.place_average) >= minimum,
                getattr(Place, columns.place_rating_count) >= MIN_ASPECT_RATINGS,
            )

        within = stmt.where(ST_DWithin(place_geo, query_geo, radius_km * 1000))
        rows = (await self.db.execute(within.order_by("distance_m").limit(limit).offset(offset))).all()
        if not rows and inside_place_id is not None and radius_km > 0:  # a radius of 0 or less asks for nothing
            # An empty later page only means the radius results ran out; fall back only if there were none.
            none_within = (
                offset == 0
                or not (await self.db.execute(select(within.with_only_columns(Place.id).limit(1).exists()))).scalar()
            )
            if none_within:
                rows = (await self.db.execute(stmt.order_by("distance_m").limit(limit).offset(offset))).all()

        results = []
        for place, distance_m in rows:
            results.append({"place": place, "distance_km": round(distance_m / 1000, 2)})
        return results

    async def set_boundary(self, place_id: uuid.UUID, boundary: Any | None) -> None:
        """Set or clear a Place's Boundary."""
        await self.db.execute(update(Place).where(Place.id == place_id).values(boundary=boundary))
        await self.db.commit()

    async def boundaries_of(self, place_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Any]:
        """The Boundaries of those of these Places that have one, keyed by Place id, in one query."""
        rows = await self.db.execute(
            select(Place.id, Place.boundary).where(Place.id.in_(place_ids), Place.boundary.is_not(None))
        )
        return {row.id: row.boundary for row in rows}

    async def set_cover_photo(self, place_id: uuid.UUID, photo_id: uuid.UUID | None) -> None:
        """Choose a Place's Cover Photo, or go back to the automatic one with None."""
        await self.db.execute(update(Place).where(Place.id == place_id).values(cover_photo_id=photo_id))
        await self.db.commit()

    async def enclosing_boundaries(self, lat: float, lng: float) -> list[Place]:
        """Places whose Boundary contains (lat, lng), innermost (smallest) first."""
        point = func.ST_SetSRID(func.ST_MakePoint(lng, lat), 4326)
        stmt = (
            select(Place)
            .where(Place.boundary.is_not(None), func.ST_Covers(Place.boundary, point))
            .order_by(func.ST_Area(Place.boundary))
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def possible_duplicates(
        self, name: str, lat: float, lng: float, parent_place_id: uuid.UUID | None
    ) -> list[Place]:
        """Places named like ``name``, within ``DUPLICATE_RADIUS_M`` of (lat, lng) or inside the same Parent Place.

        Same-parent matches (at any depth below it) ignore distance: pins inside large reserves are
        imprecise (ADR 0001).
        Most similar first.
        """
        query_geo = cast(func.ST_SetSRID(func.ST_MakePoint(lng, lat), 4326), Geography)
        similarity = func.similarity(func.lower(Place.name), name.lower())
        close_by = ST_DWithin(cast(Place.location, Geography), query_geo, DUPLICATE_RADIUS_M)
        stmt = (
            select(Place)
            .where(
                close_by if parent_place_id is None else or_(close_by, Place.id.in_(_nested_in(parent_place_id))),
                similarity >= DUPLICATE_NAME_SIMILARITY,
                # The Places it will sit inside enclose it; they aren't copies of it.
                Place.id.not_in(_enclosing(parent_place_id)) if parent_place_id is not None else true(),
            )
            .order_by(similarity.desc())
            .limit(MAX_POSSIBLE_DUPLICATES)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def refresh_aggregates(
        self, place_ids: Sequence[uuid.UUID], today: date | None = None, commit: bool = True
    ) -> None:
        """Recompute and persist denormalised aggregate columns for these places, in a few batched queries.

        Called when a Review is approved, and nightly so ratings age out of
        ``RATING_WINDOW`` (``today`` defaults to the real date). Only Approved reviews count. Every Aspect is counted
        by the same rules (see ``_counted_ratings``); totals and tourism type
        use the full Approved history. ``commit=False`` makes it part of a larger transaction.
        """
        from src.models.reviews import Review  # local import avoids circular dep

        if not place_ids:
            return
        # Lock the rows first (in id order, so batches can't deadlock): a concurrent
        # approval then waits and sees this one's committed review instead of
        # overwriting the aggregates with a count that misses it.
        await self.db.execute(select(Place.id).where(Place.id.in_(place_ids)).order_by(Place.id).with_for_update())
        approved = and_(Review.place_id.in_(place_ids), Review.moderation_status == ModerationStatus.APPROVED)

        ratings = await self._counted_ratings(approved, today or date.today())

        history = {
            row.place_id: row
            for row in await self.db.execute(
                select(
                    Review.place_id,
                    func.count(Review.id).label("total"),
                    func.max(Review.created_at).label("last_at"),
                )
                .where(approved)
                .group_by(Review.place_id)
            )
        }

        # Dominant tourism type: each place's most frequently used category
        by_type = (
            select(
                Review.place_id,
                Review.tourism_type,
                func.row_number()
                .over(partition_by=Review.place_id, order_by=func.count(Review.id).desc())
                .label("rank"),
            )
            .where(approved)
            .group_by(Review.place_id, Review.tourism_type)
            .subquery()
        )
        dominant = {
            row.place_id: row.tourism_type
            for row in await self.db.execute(
                select(by_type.c.place_id, by_type.c.tourism_type).where(by_type.c.rank == 1)
            )
        }

        updates = []
        for place_id in set(place_ids):
            seen = history.get(place_id)
            updates.append(
                {
                    "id": place_id,
                    **ratings.get(place_id, _NO_RATINGS),
                    "total_reviews": int(seen.total) if seen else 0,
                    "last_review_at": seen.last_at if seen else None,
                    "dominant_tourism_type": dominant.get(place_id),
                }
            )
        await self.db.execute(update(Place), updates)
        if commit:
            await self.db.commit()

    async def ids_with_reviews(self, after: uuid.UUID | None, limit: int) -> list[uuid.UUID]:
        """Return ids of places that have Approved reviews, in id order, for batched refreshes."""
        from src.models.reviews import Review  # local import avoids circular dep

        stmt = (
            select(Review.place_id)
            .where(Review.moderation_status == ModerationStatus.APPROVED)
            .group_by(Review.place_id)
            .order_by(Review.place_id)
            .limit(limit)
        )
        if after is not None:
            stmt = stmt.where(Review.place_id > after)
        return list((await self.db.execute(stmt)).scalars().all())

    async def _counted_ratings(self, approved: Any, today: date) -> dict[uuid.UUID, dict[str, float | int]]:
        """Return each place's Aspect average and counted-ratings columns, in one query.

        Per place and Aspect, only each user's latest rating of it counts, so
        repeat visits don't multiply one opinion and skipping the Aspect on a
        later visit keeps the earlier rating (reviews whose author was deleted
        each count as their own voice). Of those, only visits within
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
                    partition_by=(Review.place_id, voice),
                    # Reviews that rated this Aspect sort first, newest visit first.
                    order_by=(rating.is_(None), Review.visited_on.desc(), Review.created_at.desc(), Review.id.desc()),
                )
                .label(f"{aspect}_rank"),
            ]
        reviews = select(Review.place_id, Review.visited_on, *per_aspect).where(approved).subquery()
        is_recent = reviews.c.visited_on >= today - RATING_WINDOW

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
        rows = await self.db.execute(select(reviews.c.place_id, *totals).group_by(reviews.c.place_id))

        result: dict[uuid.UUID, dict[str, float | int]] = {}
        for row in rows:
            values: dict[str, float | int] = {}
            for aspect, columns in ASPECT_COLUMNS.items():
                scope = "recent" if row._mapping[f"{aspect}_recent_count"] >= MIN_ASPECT_RATINGS else "all"
                values[columns.place_average] = float(row._mapping[f"{aspect}_{scope}_avg"] or 0)
                values[columns.place_rating_count] = int(row._mapping[f"{aspect}_{scope}_count"] or 0)
            result[row.place_id] = values
        return result


# Aggregate values for a place with no Approved reviews.
_NO_RATINGS: dict[str, float | int] = {
    name: 0 for columns in ASPECT_COLUMNS.values() for name in (columns.place_average, columns.place_rating_count)
}


def _nested_in(place_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """Ids of every Place nested below ``place_id``, at any depth, as a subquery (one recursive CTE)."""
    nested = select(Place.id).where(Place.parent_place_id == place_id).cte("nested", recursive=True)
    nested = nested.union(select(Place.id).where(Place.parent_place_id == nested.c.id))
    return select(nested.c.id)


def _enclosing(place_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """Ids of ``place_id`` and every Place it sits inside, at any depth, as a subquery (one recursive CTE)."""
    chain = select(Place.id).where(Place.id == place_id).cte("enclosing", recursive=True)
    chain = chain.union(select(Place.parent_place_id).where(Place.id == chain.c.id, Place.parent_place_id.is_not(None)))
    return select(chain.c.id)
