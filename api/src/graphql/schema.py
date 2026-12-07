"""Strawberry GraphQL schema.

Enums are imported from ``src.models.enums`` (real Python enum.Enum subclasses)
and wrapped with ``strawberry.enum`` so they become valid GraphQL enum types.

Object types mirror the REST schemas but use Strawberry annotations.
All resolvers delegate to the same service layer used by the REST routers.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime

import strawberry
from strawberry.extensions import QueryDepthLimiter
from strawberry.types import Info

from graphql import GraphQLError
from src.events import place_security_channel, review_added_channel, subscribe
from src.graphql.context import event_session, user_from_context
from src.graphql.errors import user_message
from src.models.enums import (
    Aspect,
    CheckStage,
    ModerationStatus,
    ModeratorDecision,
    NotificationKind,
    PlaceKind,
    ReportReason,
    SafetyLabel,
    TourismType,
    UserRole,
)
from src.repositories.events_repository import EventsRepository
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository
from src.repositories.place_repository import PlaceRepository
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.repositories.user_repository import UserRepository
from src.repositories.vote_repository import VoteRepository
from src.schemas.auth import LoginInput as LoginSchema
from src.schemas.auth import SignUpInput as SignUpSchema
from src.schemas.places import ChildSafetySummary, PlaceOut
from src.schemas.places import CreatePlaceInput as CreatePlaceSchema
from src.schemas.reviews import CreateReviewInput as CreateReviewSchema
from src.schemas.reviews import ReviewOut
from src.schemas.reviews import VoteInput as VoteSchema
from src.services.auth_service import AuthService
from src.services.moderation_service import ModerationService
from src.services.moderator_service import ModeratorService, QueuedPhoto, QueuedReview
from src.services.notification_service import NotificationService
from src.services.photo_service import PhotoService
from src.services.place_service import PlaceService
from src.services.report_service import ReportService
from src.services.review_service import ReviewService
from src.services.vote_service import VoteService

# ---------------------------------------------------------------------------
# ENUMS  (wrap real Python enums — this is what Strawberry requires)
# ---------------------------------------------------------------------------
GQLUserRole = strawberry.enum(UserRole)
GQLTourismType = strawberry.enum(TourismType)
GQLPlaceKind = strawberry.enum(PlaceKind)
GQLAspect = strawberry.enum(Aspect)
GQLModerationStatus = strawberry.enum(ModerationStatus)
GQLSafetyLabel = strawberry.enum(SafetyLabel)
GQLReportReason = strawberry.enum(ReportReason)
GQLModeratorDecision = strawberry.enum(ModeratorDecision)
GQLNotificationKind = strawberry.enum(NotificationKind)
GQLCheckStage = strawberry.enum(CheckStage)

# The most Photos one gallery field returns.
MAX_GALLERY_PAGE = 50
MAX_QUEUE_PAGE = 50
MAX_MY_PAGE = 50  # myReviews and myPlaces


# ---------------------------------------------------------------------------
# OBJECT TYPES
# ---------------------------------------------------------------------------
@strawberry.type
class GQLUser:
    """Public user profile."""

    id: strawberry.ID
    name: str
    role: GQLUserRole  # type: ignore[valid-type]
    reputation_score: float
    is_verified: bool
    is_moderator: bool
    created_at: datetime


@strawberry.type
class GQLAspectSummary:
    """A place's standing in one Aspect; ``average`` is null until enough people rated it."""

    aspect: GQLAspect  # type: ignore[valid-type]
    average: float | None
    rating_count: int


@strawberry.type
class GQLChildSafetySummary:
    """How many of a place's Child Places carry each Safety Label."""

    safe: int
    caution: int
    avoid: int
    unrated: int


@strawberry.type
class GQLPhoto:
    """A Photo on a Review; ``url`` and ``thumbnailUrl`` serve files only once it is Approved."""

    id: strawberry.ID
    review_id: strawberry.ID
    place_id: strawberry.ID
    url: str
    thumbnail_url: str
    moderation_status: GQLModerationStatus  # type: ignore[valid-type]
    moderation_reason: str | None
    is_published: bool = strawberry.field(
        description="Its files are public, so url and thumbnailUrl load; a decision commits before they move."
    )
    created_at: datetime


@strawberry.type
class GQLPhotoUpload:
    """Where to PUT a Photo's bytes (with the same Content-Type), before calling confirmPhotoUpload."""

    photo_id: strawberry.ID
    upload_url: str


@strawberry.type
class GQLPoint:
    """A point on the map."""

    lat: float
    lng: float


@strawberry.type
class GQLPlace:
    """A named, geolocated place with aggregated safety data."""

    id: strawberry.ID
    name: str
    kind: GQLPlaceKind  # type: ignore[valid-type]
    lat: float
    lng: float
    address: str | None
    city: str | None
    country: str | None
    average_safety_score: float
    safety_label: GQLSafetyLabel  # type: ignore[valid-type]
    total_reviews: int
    aspects: list[GQLAspectSummary]
    dominant_tourism_type: GQLTourismType | None  # type: ignore[valid-type]
    created_by_id: strawberry.ID | None
    is_discovered_by_me: bool
    last_review_at: datetime | None
    created_at: datetime
    distance_km: float | None = None  # Only set by nearby_places
    parent_place_id: strawberry.Private[uuid.UUID | None] = None

    @strawberry.field
    async def parent_place(self, info: Info) -> GQLPlace | None:
        """The Place this one sits inside, if any."""
        if self.parent_place_id is None:
            return None
        parent = await info.context["place_loaders"].place.load(self.parent_place_id)
        return _gql_place(parent) if parent else None

    @strawberry.field
    async def boundary(self, info: Info) -> list[GQLPoint] | None:
        """A large Place's outline (GLOSSARY.md: Boundary): its corners in order, the last joining the first."""
        corners = await info.context["place_loaders"].boundary.load(uuid.UUID(self.id))
        return None if corners is None else [GQLPoint(lat=lat, lng=lng) for lat, lng in corners]

    @strawberry.field
    async def child_places(self, info: Info) -> list[GQLPlace]:
        """The Places sitting directly inside this one."""
        children = await info.context["place_loaders"].children.load(uuid.UUID(self.id))
        return [_gql_place(c) for c in children]

    @strawberry.field
    async def child_safety_summary(self, info: Info) -> GQLChildSafetySummary:
        """Child Places counted by Safety Label; their ratings never roll up into this place."""
        children = await info.context["place_loaders"].children.load(uuid.UUID(self.id))
        return GQLChildSafetySummary(**ChildSafetySummary.of(children).model_dump())

    @strawberry.field
    async def photos(self, info: Info, limit: int = 20) -> list[GQLPhoto]:
        """The Place's Gallery: its newest public Photos, at most ``limit`` (up to 50)."""
        if not 1 <= limit <= MAX_GALLERY_PAGE:
            raise GraphQLError(f"limit must be between 1 and {MAX_GALLERY_PAGE}")
        photos = await info.context["place_loaders"].gallery.load((uuid.UUID(self.id), limit))
        return [_gql_photo(p) for p in photos]

    @strawberry.field
    async def cover_photo(self, info: Info) -> GQLPhoto | None:
        """The Photo shown for this Place: from its highest-voted Review, the newest on ties."""
        cover = await info.context["place_loaders"].cover.load(uuid.UUID(self.id))
        return _gql_photo(cover) if cover else None


@strawberry.type
class GQLReview:
    """A safety-focused review of a place."""

    id: strawberry.ID
    place_id: strawberry.ID
    author_id: strawberry.ID | None
    role_at_time: GQLUserRole  # type: ignore[valid-type]
    safety_score: int
    tourism_type: GQLTourismType  # type: ignore[valid-type]
    text: str | None
    visited_on: date
    food_rating: int | None
    cleanliness_rating: int | None
    value_rating: int | None
    accessibility_rating: int | None
    transport_rating: int | None
    moderation_status: GQLModerationStatus  # type: ignore[valid-type]
    moderation_reason: str | None
    upvote_count: int
    downvote_count: int
    my_vote: bool | None
    created_at: datetime

    @strawberry.field
    async def author_name(self, info: Info) -> str | None:
        """Its author's first name and last initial, or null once they've deleted their account (batched)."""
        if self.author_id is None:
            return None
        return await info.context["place_loaders"].author_name.load(uuid.UUID(self.author_id))

    @strawberry.field
    async def place_name(self, info: Info) -> str:
        """The name of the Place reviewed (batched with the other Reviews' Places: one query per list)."""
        place = await info.context["place_loaders"].place.load(uuid.UUID(self.place_id))
        assert place is not None  # a Review is deleted with its Place (ON DELETE CASCADE)
        return place.name

    @strawberry.field
    async def photos(self, info: Info) -> list[GQLPhoto]:
        """The Review's Approved Photos; its author also sees their others, with each one's Moderation Status."""
        photos = await info.context["place_loaders"].review_photos.load(uuid.UUID(self.id))
        return [_gql_photo(p) for p in photos]


@strawberry.type
class GQLNotification:
    """In-app alert: a Review of your Place was published, or your Review was Rejected (``reason`` says why)."""

    id: strawberry.ID
    kind: GQLNotificationKind  # type: ignore[valid-type]
    reason: str | None
    place_id: strawberry.ID
    place_name: str | None
    review_id: strawberry.ID
    photo_id: strawberry.ID | None
    reviewer_role: GQLUserRole | None  # type: ignore[valid-type]
    is_read: bool
    created_at: datetime


@strawberry.type
class GQLCheckVerdict:
    """What the Automated Check decided about a Review or Photo at one stage, and why (docs/adr/0006)."""

    stage: GQLCheckStage  # type: ignore[valid-type]
    outcome: GQLModerationStatus  # type: ignore[valid-type]
    reason: str | None
    checked_at: datetime


def _gql_verdicts(verdicts) -> list[GQLCheckVerdict]:
    return [
        GQLCheckVerdict(stage=v.stage, outcome=v.outcome, reason=v.reason, checked_at=v.checked_at) for v in verdicts
    ]


@strawberry.type
class GQLQueuedReview:
    """A Review waiting for a Moderator: why users Reported it (not who), and the check's verdicts."""

    review: GQLReview
    report_reasons: list[GQLReportReason]  # type: ignore[valid-type]
    check_verdicts: list[GQLCheckVerdict]


@strawberry.type
class GQLQueuedPhoto:
    """A Photo waiting for a Moderator: Report reasons (not who), and a private link valid for 15 minutes."""

    photo: GQLPhoto
    report_reasons: list[GQLReportReason]  # type: ignore[valid-type]
    view_url: str
    check_verdicts: list[GQLCheckVerdict]


@strawberry.type
class GQLModeratorQueue:
    """Everything that Needs Review, oldest first."""

    reviews: list[GQLQueuedReview]
    photos: list[GQLQueuedPhoto]
    rejected_reviews: list[GQLQueuedReview]  # by the Automated Check in the last 30 days: may be overturned
    rejected_photos: list[GQLQueuedPhoto]


def _gql_queued_review(q: QueuedReview) -> GQLQueuedReview:
    return GQLQueuedReview(
        review=_gql_review(q.review), report_reasons=q.report_reasons, check_verdicts=_gql_verdicts(q.check_verdicts)
    )


def _gql_queued_photo(q: QueuedPhoto) -> GQLQueuedPhoto:
    return GQLQueuedPhoto(
        photo=_gql_photo(q.photo),
        report_reasons=q.report_reasons,
        view_url=q.view_url,
        check_verdicts=_gql_verdicts(q.check_verdicts),
    )


@strawberry.type
class GQLToken:
    """JWT bearer token returned after successful authentication."""

    access_token: str
    token_type: str


# ---------------------------------------------------------------------------
# INPUT TYPES
# ---------------------------------------------------------------------------
@strawberry.input
class AspectMinimumInput:
    """Only Places whose ``aspect`` average is at least ``min`` (Unrated Aspects never match)."""

    aspect: GQLAspect  # type: ignore[valid-type]
    min: float


@strawberry.input
class PointInput:
    """A point on the map."""

    lat: float
    lng: float


@strawberry.input
class SignUpInput:
    """Registration payload."""

    name: str
    email: str
    phone: str | None = None
    role: GQLUserRole  # type: ignore[valid-type]
    password: str


@strawberry.input
class LoginInput:
    """Login payload."""

    email: str
    password: str


@strawberry.input
class CreatePlaceInput:
    """Payload for adding a new place."""

    name: str
    lat: float
    lng: float
    kind: GQLPlaceKind  # type: ignore[valid-type]
    parent_place_id: uuid.UUID | None = None  # the Place this one sits inside
    address: str | None = None
    city: str | None = None
    country: str | None = None


@strawberry.input
class CreateReviewInput:
    """Payload for submitting a review."""

    place_id: uuid.UUID
    safety_score: int  # 1–5
    tourism_type: GQLTourismType  # type: ignore[valid-type]
    text: str | None = None
    visited_on: date | None = None  # defaults to today; can't be in the future
    food_rating: int | None = None  # each optional Aspect Rating is 1–5
    cleanliness_rating: int | None = None
    value_rating: int | None = None
    accessibility_rating: int | None = None
    transport_rating: int | None = None


@strawberry.input
class VoteInput:
    """Payload for casting a vote."""

    review_id: uuid.UUID
    is_upvote: bool


# ---------------------------------------------------------------------------
# HELPERS  (auth guard + ORM/schema → GraphQL type mappers)
# ---------------------------------------------------------------------------
def _require_user(info: Info) -> dict:
    """Return the authenticated user from context or raise a GraphQL error.

    ``current_user`` is ``{"user_id": UUID, "role": str}`` (see
    ``get_graphql_context``).
    """
    user = info.context.get("current_user")
    if user is None:
        raise GraphQLError("Authentication required")
    return user


def _subscription_user(info: Info) -> dict:
    """Authenticate a subscription via HTTP header or WS connection params."""
    user = user_from_context(info.context)
    if user is None:
        raise GraphQLError("Authentication required")
    return user


def _gql_user(u) -> GQLUser:
    return GQLUser(
        id=strawberry.ID(str(u.id)),
        name=u.name,
        role=u.role,
        reputation_score=u.reputation_score,
        is_verified=u.is_verified,
        is_moderator=u.is_moderator,
        created_at=u.created_at,
    )


def _gql_place(p) -> GQLPlace:
    """Map a ``PlaceOut`` or ``PlaceListItem`` to ``GQLPlace``.

    List items lack the detail-only fields, so those fall back to None/False.
    """
    created_by = getattr(p, "created_by_id", None)
    return GQLPlace(
        id=strawberry.ID(str(p.id)),
        name=p.name,
        kind=p.kind,
        lat=p.lat,
        lng=p.lng,
        address=getattr(p, "address", None),
        city=p.city,
        country=p.country,
        average_safety_score=p.average_safety_score,
        safety_label=p.safety_label,
        total_reviews=p.total_reviews,
        aspects=[GQLAspectSummary(aspect=a.aspect, average=a.average, rating_count=a.rating_count) for a in p.aspects],
        dominant_tourism_type=p.dominant_tourism_type,
        created_by_id=strawberry.ID(str(created_by)) if created_by else None,
        is_discovered_by_me=getattr(p, "is_discovered_by_me", False),
        last_review_at=getattr(p, "last_review_at", None),
        created_at=p.created_at,
        distance_km=getattr(p, "distance_km", None),
        parent_place_id=p.parent_place_id,
    )


def _gql_review(r) -> GQLReview:
    return GQLReview(
        id=strawberry.ID(str(r.id)),
        place_id=strawberry.ID(str(r.place_id)),
        author_id=strawberry.ID(str(r.author_id)) if r.author_id else None,
        role_at_time=r.role_at_time,
        safety_score=r.safety_score,
        tourism_type=r.tourism_type,
        text=r.text,
        visited_on=r.visited_on,
        food_rating=r.food_rating,
        cleanliness_rating=r.cleanliness_rating,
        value_rating=r.value_rating,
        accessibility_rating=r.accessibility_rating,
        transport_rating=r.transport_rating,
        moderation_status=r.moderation_status,
        moderation_reason=r.moderation_reason,
        upvote_count=r.upvote_count,
        downvote_count=r.downvote_count,
        my_vote=r.my_vote,
        created_at=r.created_at,
    )


def _gql_photo(p) -> GQLPhoto:
    return GQLPhoto(
        id=strawberry.ID(str(p.id)),
        review_id=strawberry.ID(str(p.review_id)),
        place_id=strawberry.ID(str(p.place_id)),
        url=p.url,
        thumbnail_url=p.thumbnail_url,
        moderation_status=p.moderation_status,
        moderation_reason=p.moderation_reason,
        is_published=p.is_published,
        created_at=p.created_at,
    )


def _moderation_service(info: Info) -> ModerationService:
    db = info.context["db"]
    return ModerationService(
        ReviewRepository(db),
        PlaceRepository(db),
        NotificationRepository(db),
        EventsRepository(info.context["valkey"]),
        review_photos=_photo_service(info),
    )


def _report_service(info: Info) -> ReportService:
    db = info.context["db"]
    return ReportService(
        ReportRepository(db),
        ReviewRepository(db),
        _moderation_service(info),
        PhotoRepository(db),
        PhotoStorageRepository(),
    )


def _moderator_service(info: Info) -> ModeratorService:
    db = info.context["db"]
    moderation = _moderation_service(info)
    return ModeratorService(
        UserRepository(db),
        ReviewRepository(db),
        ReportRepository(db),
        moderation,
        PhotoRepository(db),
        PhotoStorageRepository(),
        NotificationRepository(db),
        PlaceRepository(db),
    )


def _photo_service(info: Info) -> PhotoService:
    db = info.context["db"]
    return PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository())


def _gql_notification(n) -> GQLNotification:
    return GQLNotification(
        id=strawberry.ID(str(n.id)),
        kind=n.kind,
        reason=n.reason,
        place_id=strawberry.ID(str(n.place_id)),
        place_name=n.place_name,
        review_id=strawberry.ID(str(n.review_id)),
        photo_id=strawberry.ID(str(n.photo_id)) if n.photo_id else None,
        reviewer_role=n.reviewer_role,
        is_read=n.is_read,
        created_at=n.created_at,
    )


# ---------------------------------------------------------------------------
# QUERY RESOLVERS
# ---------------------------------------------------------------------------
@strawberry.type
class Query:
    """Read-only queries."""

    @strawberry.field
    async def me(self, info: Info) -> GQLUser | None:
        """Return the currently authenticated user, or null if unauthenticated."""
        user = info.context.get("current_user")
        if user is None:
            return None
        service = AuthService(UserRepository(info.context["db"]))
        try:
            profile = await service.get_current_user(str(user["user_id"]))
        except ValueError:
            return None
        return _gql_user(profile)

    @strawberry.field
    async def place(self, info: Info, place_id: strawberry.ID) -> GQLPlace | None:
        """Return a single place by ID."""
        user = info.context.get("current_user")
        service = PlaceService(PlaceRepository(info.context["db"]))
        place = await service.get_place(
            uuid.UUID(place_id),
            current_user_id=user["user_id"] if user else None,
        )
        return _gql_place(place) if place else None

    @strawberry.field
    async def nearby_places(
        self,
        info: Info,
        lat: float,
        lng: float,
        radius_km: float = 10.0,
        min_safety_score: float | None = None,
        tourism_type: GQLTourismType | None = None,  # type: ignore[valid-type]
        aspect_minimums: list[AspectMinimumInput] | None = None,
        kinds: list[GQLPlaceKind] | None = None,  # type: ignore[valid-type]  # omitted or empty: any kind
        # Any depth below that Place, not the Place itself. If nothing inside matches within radius_km,
        # the whole Place is searched (nearest first): large Places reach far beyond any sensible radius.
        inside_place_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[GQLPlace]:
        """Return places within radius_km ordered by distance, matching every filter given.

        With insidePlaceId, if nothing inside matches within radius_km, the radius is dropped.
        """
        user = info.context.get("current_user")
        service = PlaceService(PlaceRepository(info.context["db"]))
        items = await service.get_nearby(
            lat=lat,
            lng=lng,
            radius_km=radius_km,
            min_safety_score=min_safety_score,
            tourism_type=tourism_type.value if tourism_type else None,
            aspect_minimums=[(Aspect(m.aspect), m.min) for m in aspect_minimums or []],
            kinds=[PlaceKind(k) for k in kinds or []],
            inside_place_id=inside_place_id,
            limit=limit,
            offset=offset,
            current_user_id=user["user_id"] if user else None,
        )
        return [_gql_place(i) for i in items]

    @strawberry.field
    async def place_reviews(
        self,
        info: Info,
        place_id: strawberry.ID,
        limit: int = 20,
        offset: int = 0,
    ) -> list[GQLReview]:
        """Return a place's Approved reviews (plus your own in any status), newest first."""
        user = info.context.get("current_user")
        service = ReviewService(
            ReviewRepository(info.context["db"]),
            PlaceRepository(info.context["db"]),
            NotificationRepository(info.context["db"]),
        )
        reviews = await service.get_place_reviews(
            uuid.UUID(place_id), limit=limit, offset=offset, viewer_id=user["user_id"] if user else None
        )
        return [_gql_review(r) for r in reviews]

    @strawberry.field
    async def my_reviews(self, info: Info, limit: int = 20) -> list[GQLReview]:
        """Return reviews written by the authenticated user, newest first, at most ``limit`` (up to 50)."""
        user = _require_user(info)
        if not 1 <= limit <= MAX_MY_PAGE:
            raise GraphQLError(f"limit must be between 1 and {MAX_MY_PAGE}")
        service = ReviewService(
            ReviewRepository(info.context["db"]),
            PlaceRepository(info.context["db"]),
            NotificationRepository(info.context["db"]),
        )
        reviews = await service.get_my_reviews(user["user_id"], limit=limit)
        return [_gql_review(r) for r in reviews]

    @strawberry.field
    async def my_places(self, info: Info, limit: int = 50) -> list[GQLPlace]:
        """Return the Places the authenticated user added, newest first, at most ``limit`` (up to 50)."""
        user = _require_user(info)
        if not 1 <= limit <= MAX_MY_PAGE:
            raise GraphQLError(f"limit must be between 1 and {MAX_MY_PAGE}")
        service = PlaceService(PlaceRepository(info.context["db"]))
        places = await service.get_my_places(user["user_id"], limit=limit)
        return [_gql_place(p) for p in places]

    @strawberry.field
    async def suggested_parent_places(self, info: Info, lat: float, lng: float) -> list[GQLPlace]:
        """Places whose Boundary contains this point, innermost first: suggestions for a new Place's parent."""
        places = await PlaceService(PlaceRepository(info.context["db"])).suggested_parent_places(lat, lng)
        return [_gql_place(p) for p in places]

    @strawberry.field
    async def possible_duplicates(
        self,
        info: Info,
        name: str,
        lat: float,
        lng: float,
        parent_place_id: uuid.UUID | None = None,
    ) -> list[GQLPlace]:
        """Places that may be the one about to be added: similarly named, and nearby or under the same parent."""
        service = PlaceService(PlaceRepository(info.context["db"]))
        places = await service.possible_duplicates(name, lat, lng, parent_place_id)
        return [_gql_place(p) for p in places]

    @strawberry.field
    async def moderator_queue(self, info: Info, limit: int = 50, offset: int = 0) -> GQLModeratorQueue:
        """Content that Needs Review, oldest first (Moderators only)."""
        user = _require_user(info)
        if not 1 <= limit <= MAX_QUEUE_PAGE:
            raise GraphQLError(f"limit must be between 1 and {MAX_QUEUE_PAGE}")
        if offset < 0:
            raise GraphQLError("offset can't be negative")
        try:
            queued = await _moderator_service(info).queue(user["user_id"], limit=limit, offset=offset)
        except PermissionError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return GQLModeratorQueue(
            reviews=[_gql_queued_review(q) for q in queued.reviews],
            photos=[_gql_queued_photo(q) for q in queued.photos],
            rejected_reviews=[_gql_queued_review(q) for q in queued.rejected_reviews],
            rejected_photos=[_gql_queued_photo(q) for q in queued.rejected_photos],
        )

    @strawberry.field
    async def notifications(
        self,
        info: Info,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[GQLNotification]:
        """Return in-app notifications for the authenticated user."""
        user = _require_user(info)
        service = NotificationService(NotificationRepository(info.context["db"]))
        notifs = await service.get_notifications(user_id=user["user_id"], unread_only=unread_only, limit=limit)
        return [_gql_notification(n) for n in notifs]


# ---------------------------------------------------------------------------
# MUTATION RESOLVERS
# ---------------------------------------------------------------------------
@strawberry.type
class Mutation:
    """Write operations."""

    @strawberry.mutation
    async def sign_up(self, info: Info, data: SignUpInput) -> GQLToken:
        """Register a new user and return a JWT."""
        service = AuthService(UserRepository(info.context["db"]))
        try:
            token = await service.sign_up(
                SignUpSchema(
                    name=data.name,
                    email=data.email,
                    phone=data.phone,
                    role=data.role,
                    password=data.password,
                )
            )
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return GQLToken(access_token=token.access_token, token_type=token.token_type)

    @strawberry.mutation
    async def login(self, info: Info, data: LoginInput) -> GQLToken:
        """Authenticate and return a JWT."""
        service = AuthService(UserRepository(info.context["db"]))
        try:
            token = await service.login(LoginSchema(email=data.email, password=data.password))
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return GQLToken(access_token=token.access_token, token_type=token.token_type)

    @strawberry.mutation
    async def create_place(self, info: Info, data: CreatePlaceInput) -> GQLPlace:
        """Add a new place to the map."""
        user = _require_user(info)
        service = PlaceService(PlaceRepository(info.context["db"]))
        try:
            place = await service.create_place(
                CreatePlaceSchema(
                    name=data.name,
                    lat=data.lat,
                    lng=data.lng,
                    kind=data.kind,
                    parent_place_id=data.parent_place_id,
                    address=data.address,
                    city=data.city,
                    country=data.country,
                ),
                created_by_id=user["user_id"],
            )
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_place(place)

    @strawberry.mutation
    async def set_boundary(self, info: Info, place_id: uuid.UUID, points: list[PointInput] | None) -> GQLPlace:
        """Outline a large Place (it closes itself), or remove its Boundary with null (Moderators only)."""
        user = _require_user(info)
        db = info.context["db"]
        try:
            place = await PlaceService(PlaceRepository(db), UserRepository(db)).set_boundary(
                place_id, None if points is None else [(p.lat, p.lng) for p in points], user_id=user["user_id"]
            )
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_place(place)

    @strawberry.mutation
    async def set_cover_photo(self, info: Info, place_id: uuid.UUID, photo_id: uuid.UUID | None) -> GQLPlace:
        """Choose a Place's Cover Photo, or go back to the automatic one with null (Moderators only)."""
        user = _require_user(info)
        try:
            await _moderator_service(info).set_cover_photo(user["user_id"], place_id, photo_id)
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        place = await PlaceService(PlaceRepository(info.context["db"])).get_place(place_id, user["user_id"])
        if place is None:
            raise GraphQLError("Place not found")
        return _gql_place(place)

    @strawberry.mutation
    async def set_parent_place(
        self,
        info: Info,
        place_id: uuid.UUID,
        parent_place_id: uuid.UUID | None,
    ) -> GQLPlace:
        """Move a place into a Parent Place, or to the top level with null (its Discoverer or a Moderator)."""
        user = _require_user(info)
        service = PlaceService(PlaceRepository(info.context["db"]), UserRepository(info.context["db"]))
        try:
            place = await service.set_parent_place(place_id, parent_place_id, user_id=user["user_id"])
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_place(place)

    @strawberry.mutation
    async def create_review(self, info: Info, data: CreateReviewInput) -> GQLReview:
        """Submit a safety review for a place."""
        user = _require_user(info)
        service = ReviewService(
            ReviewRepository(info.context["db"]),
            PlaceRepository(info.context["db"]),
            NotificationRepository(info.context["db"]),
            valkey=info.context["valkey"],
        )
        try:
            review = await service.create_review(
                data=CreateReviewSchema(
                    place_id=data.place_id,
                    safety_score=data.safety_score,
                    tourism_type=data.tourism_type,
                    text=data.text,
                    visited_on=data.visited_on,
                    food_rating=data.food_rating,
                    cleanliness_rating=data.cleanliness_rating,
                    value_rating=data.value_rating,
                    accessibility_rating=data.accessibility_rating,
                    transport_rating=data.transport_rating,
                ),
                author_id=user["user_id"],
                author_role=user["role"],
            )
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_review(review)

    @strawberry.mutation
    async def vote_review(self, info: Info, data: VoteInput) -> GQLReview:
        """Upvote or downvote a review."""
        user = _require_user(info)
        service = VoteService(
            VoteRepository(info.context["db"]),
            ReviewRepository(info.context["db"]),
            UserRepository(info.context["db"]),
        )
        try:
            review = await service.cast_vote(
                review_id=data.review_id,
                voter_id=user["user_id"],
                data=VoteSchema(is_upvote=data.is_upvote),
            )
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_review(review)

    @strawberry.mutation
    async def request_photo_upload(self, info: Info, review_id: uuid.UUID, content_type: str) -> GQLPhotoUpload:
        """Start adding a Photo to your Review: returns a short-lived URL to PUT the image to."""
        user = _require_user(info)
        try:
            upload = await _photo_service(info).request_upload(review_id, content_type, user["user_id"])
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return GQLPhotoUpload(photo_id=strawberry.ID(str(upload.photo_id)), upload_url=upload.upload_url)

    @strawberry.mutation
    async def cancel_photo_upload(self, info: Info, photo_id: uuid.UUID) -> bool:
        """Give up on a Photo whose upload failed, so it stops counting toward the Review's 10."""
        user = _require_user(info)
        try:
            return await _photo_service(info).cancel_upload(photo_id, user["user_id"])
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log

    @strawberry.mutation
    async def confirm_photo_upload(self, info: Info, photo_id: uuid.UUID) -> GQLPhoto:
        """Tell the server the Photo's bytes are uploaded, so it can be screened and published."""
        user = _require_user(info)
        try:
            photo = await _photo_service(info).confirm_upload(photo_id, user["user_id"])
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_photo(photo)

    @strawberry.mutation
    async def report_review(
        self,
        info: Info,
        review_id: uuid.UUID,
        reason: GQLReportReason,  # type: ignore[valid-type]
    ) -> bool:
        """Report a Review as inappropriate; enough Reports hide it until a Moderator decides."""
        user = _require_user(info)
        try:
            await _report_service(info).report_review(review_id, user["user_id"], ReportReason(reason))
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return True

    @strawberry.mutation
    async def report_photo(
        self,
        info: Info,
        photo_id: uuid.UUID,
        reason: GQLReportReason,  # type: ignore[valid-type]
    ) -> bool:
        """Report a Photo as inappropriate; enough Reports hide it until a Moderator decides."""
        user = _require_user(info)
        try:
            await _report_service(info).report_photo(photo_id, user["user_id"], ReportReason(reason))
        except ValueError as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return True

    @strawberry.mutation
    async def moderate_review(
        self,
        info: Info,
        review_id: uuid.UUID,
        decision: GQLModeratorDecision,  # type: ignore[valid-type]
        reason: str | None = None,
    ) -> GQLReview:
        """Publish (or restore) a Review that Needs Review, or Reject it with a reason (Moderators only)."""
        user = _require_user(info)
        try:
            decided = await _moderator_service(info).decide_review(
                user["user_id"], review_id, ModeratorDecision(decision), reason
            )
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_review(decided)

    @strawberry.mutation
    async def overturn_review_rejection(self, info: Info, review_id: uuid.UUID) -> GQLReview:
        """Publish a Review the Automated Check Rejected in the last 30 days (Moderators only)."""
        user = _require_user(info)
        try:
            overturned = await _moderator_service(info).overturn_review_rejection(user["user_id"], review_id)
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_review(overturned)

    @strawberry.mutation
    async def overturn_photo_rejection(self, info: Info, photo_id: uuid.UUID) -> GQLPhoto:
        """Publish a Photo the Automated Check Rejected in the last 30 days (Moderators only)."""
        user = _require_user(info)
        try:
            overturned = await _moderator_service(info).overturn_photo_rejection(user["user_id"], photo_id)
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_photo(overturned)

    @strawberry.mutation
    async def moderate_photo(
        self,
        info: Info,
        photo_id: uuid.UUID,
        decision: GQLModeratorDecision,  # type: ignore[valid-type]
        reason: str | None = None,
    ) -> GQLPhoto:
        """Publish (or restore) a Photo that Needs Review, or Reject it with a reason (Moderators only)."""
        user = _require_user(info)
        try:
            decided = await _moderator_service(info).decide_photo(
                user["user_id"], photo_id, ModeratorDecision(decision), reason
            )
        except (PermissionError, ValueError) as exc:
            raise GraphQLError(user_message(exc)) from None  # an expected user error: no chain to log
        return _gql_photo(decided)

    @strawberry.mutation
    async def mark_notification_read(self, info: Info, notification_id: uuid.UUID) -> bool:
        """Mark a single notification as read.

        Returns ``True`` if a notification owned by the caller was updated.
        """
        user = _require_user(info)
        service = NotificationService(NotificationRepository(info.context["db"]))
        return await service.mark_read(notification_id, user["user_id"])


# ---------------------------------------------------------------------------
# SUBSCRIPTION RESOLVERS (Valkey pub/sub, src/events.py)
# ---------------------------------------------------------------------------
@strawberry.type
class Subscription:
    """Real-time subscriptions over Valkey pub/sub; each event's fields use a session of their own."""

    @strawberry.subscription
    async def review_added_to_my_place(
        self,
        info: Info,
        place_id: strawberry.ID | None = None,
    ) -> AsyncIterator[GQLReview]:
        """Fires when someone reviews a place you created.

        Streams reviews of any place created by the authenticated user;
        pass ``place_id`` to narrow to a single place.
        """
        user = _subscription_user(info)
        channel = review_added_channel(user["user_id"])
        async for payload in subscribe(info.context["valkey"], channel):
            review = ReviewOut(**payload)
            if place_id is not None and str(review.place_id) != str(place_id):
                continue
            async with event_session(info.context):
                yield _gql_review(review)

    @strawberry.subscription
    async def place_security_alert(
        self,
        info: Info,
        place_id: strawberry.ID,
    ) -> AsyncIterator[GQLPlace]:
        """Fires when a place's safety label changes."""
        _subscription_user(info)  # require authentication
        channel = place_security_channel(place_id)
        async for payload in subscribe(info.context["valkey"], channel):
            async with event_session(info.context):
                yield _gql_place(PlaceOut(**payload))


# ---------------------------------------------------------------------------
# SCHEMA CONSTRUCTION
# ---------------------------------------------------------------------------
# Nested place fields (parentPlace, childPlaces) can recurse; real clients need a handful of levels.
MAX_QUERY_DEPTH = 10

schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    extensions=[lambda: QueryDepthLimiter(max_depth=MAX_QUERY_DEPTH)],
)
