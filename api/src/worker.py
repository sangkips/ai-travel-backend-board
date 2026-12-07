"""Background worker: Taskiq tasks for the Automated Check and nightly rating refresh.

Run with ``taskiq worker src.worker:broker`` and ``taskiq scheduler src.worker:scheduler``.
Postgres stays the source of truth: a Review's Moderation Status and
``next_check_at`` say what is owed, and the sweeper re-queues anything overdue,
so a job lost by Valkey only runs late.
"""

import uuid
from datetime import date, datetime

from taskiq import AsyncBroker, InMemoryBroker, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_redis import ListQueueBroker

import src.moderation
from src.database import AsyncSessionLocal
from src.repositories.events_repository import EventsRepository
from src.repositories.notification_repository import NotificationRepository
from src.repositories.photo_repository import PhotoRepository
from src.repositories.photo_storage_repository import PhotoStorageRepository
from src.repositories.place_repository import PlaceRepository
from src.repositories.report_repository import ReportRepository
from src.repositories.review_repository import ReviewRepository
from src.services.moderation_service import ModerationService
from src.services.photo_service import PhotoService
from src.services.place_service import PlaceService
from src.services.report_service import ReportService
from src.settings import settings
from src.valkey_client import open_valkey

# Tests run tasks in-process, to completion, as soon as they are queued.
# The worker waits on the queue with a blocking read that has no timeout, so
# the connection must not time out reads (redis-py 8 defaults to 5s, which
# crash-loops the worker every 5s while idle); keepalive notices dead links.
broker: AsyncBroker = (
    InMemoryBroker(await_inplace=True)
    if settings.ENVIRONMENT == "test"
    else ListQueueBroker(settings.VALKEY_URL, socket_timeout=None, socket_keepalive=True)
)
scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])

# Places refreshed per batch in the nightly pass.
REFRESH_BATCH = 500


def _now(now: str | None) -> datetime:
    return datetime.fromisoformat(now) if now else datetime.utcnow()


@broker.task(task_name="check_review")
async def check_review(review_id: str, now: str | None = None) -> None:
    """Run the Automated Check on one Pending Review (``now`` is ISO-8601, for tests)."""
    async with AsyncSessionLocal() as db, open_valkey() as valkey:
        service = ModerationService(
            ReviewRepository(db),
            PlaceRepository(db),
            NotificationRepository(db),
            EventsRepository(valkey),
            src.moderation.get_checker(),
            review_photos=PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository()),
        )
        await service.check_review(uuid.UUID(review_id), _now(now))


@broker.task(task_name="look_after_reports")
async def look_after_reports(review_id: str) -> None:
    """The Automated Check looks again at a Review that Reports hid (docs/adr/0006)."""
    async with AsyncSessionLocal() as db, open_valkey() as valkey:
        photos = PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository())
        moderation = ModerationService(
            ReviewRepository(db),
            PlaceRepository(db),
            NotificationRepository(db),
            EventsRepository(valkey),
            review_photos=photos,
        )
        service = ReportService(
            ReportRepository(db),
            ReviewRepository(db),
            moderation,
            PhotoRepository(db),
            PhotoStorageRepository(),
            src.moderation.get_checker(),
        )
        await service.look_after_reports(uuid.UUID(review_id))


@broker.task(task_name="look_after_reports_at_photo")
async def look_after_reports_at_photo(photo_id: str) -> None:
    """The Automated Check looks again at a Photo that Reports hid (docs/adr/0006)."""
    async with AsyncSessionLocal() as db:
        service = ReportService(
            ReportRepository(db),
            ReviewRepository(db),
            ModerationService(ReviewRepository(db), PlaceRepository(db), NotificationRepository(db)),
            PhotoRepository(db),
            PhotoStorageRepository(),
            src.moderation.get_checker(),
            NotificationRepository(db),
        )
        await service.look_after_reports_at_photo(uuid.UUID(photo_id))


@broker.task(task_name="process_photo")
async def process_photo(photo_id: str, now: str | None = None) -> None:
    """Clean an uploaded Photo, run its Automated Check, and publish it if Approved (``now`` is for tests)."""
    async with AsyncSessionLocal() as db:
        service = PhotoService(
            PhotoRepository(db),
            ReviewRepository(db),
            PhotoStorageRepository(),
            src.moderation.get_checker(),
            NotificationRepository(db),
        )
        await service.process(uuid.UUID(photo_id), _now(now))


@broker.task(task_name="sweep_pending_photos", schedule=[{"cron": "* * * * *"}])
async def sweep_pending_photos(now: str | None = None) -> list[str]:
    """Re-queue Pending Photos whose processing is overdue (lost job or scheduled retry)."""
    async with AsyncSessionLocal() as db:
        due = await PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository()).due_for_check(
            _now(now)
        )
    for photo_id in due:
        await process_photo.kiq(str(photo_id), now)
    return [str(photo_id) for photo_id in due]


@broker.task(task_name="discard_abandoned_uploads", schedule=[{"cron": "17 * * * *"}])
async def discard_abandoned_uploads(now: str | None = None) -> int:
    """Hourly: delete Photos whose upload was requested but never confirmed, freeing their Review's places."""
    async with AsyncSessionLocal() as db:
        return await PhotoService(
            PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository()
        ).discard_abandoned(_now(now))


@broker.task(task_name="sync_photo_files", schedule=[{"cron": "* * * * *"}])
async def sync_photo_files() -> int:
    """Retry Photo file moves that failed (files public only while a Photo and its Review are Approved)."""
    async with AsyncSessionLocal() as db:
        return await PhotoService(PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository()).sync_files()


@broker.task(task_name="delete_expired_rejected_photos", schedule=[{"cron": "43 4 * * *"}])
async def delete_expired_rejected_photos(now: str | None = None) -> int:
    """Daily: delete the files kept for Photos the Automated Check Rejected over 30 days ago (docs/adr/0006)."""
    async with AsyncSessionLocal() as db:
        return await PhotoService(
            PhotoRepository(db), ReviewRepository(db), PhotoStorageRepository()
        ).delete_expired_rejections(_now(now))


@broker.task(task_name="sweep_pending_reviews", schedule=[{"cron": "* * * * *"}])
async def sweep_pending_reviews(now: str | None = None) -> list[str]:
    """Re-queue Pending Reviews whose check is overdue (lost job or scheduled retry)."""
    async with AsyncSessionLocal() as db:
        due = await ModerationService(
            ReviewRepository(db), PlaceRepository(db), NotificationRepository(db)
        ).due_for_check(_now(now))
    for review_id in due:
        await check_review.kiq(str(review_id), now)
    return [str(review_id) for review_id in due]


@broker.task(task_name="refresh_all_place_ratings", schedule=[{"cron": "0 3 * * *"}])
async def refresh_all_place_ratings(today: str | None = None) -> int:
    """Recompute every reviewed Place's ratings so visits age out of the 12-month window.

    ``today`` (ISO date) defaults to the real date; tests pass a future one.
    """
    refreshed = 0
    after: uuid.UUID | None = None
    async with AsyncSessionLocal() as db, open_valkey() as valkey:
        places = PlaceService(PlaceRepository(db))
        events = EventsRepository(valkey)
        while batch := await places.ids_with_reviews(after, REFRESH_BATCH):
            for changed in await places.refresh_ratings(batch, date.fromisoformat(today) if today else None):
                await events.safety_label_changed(changed)
            refreshed += len(batch)
            after = batch[-1]
    return refreshed
