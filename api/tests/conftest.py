"""Shared pytest fixtures.

The end-to-end tests run the FastAPI app in-process (via httpx's ASGI
transport) against a real Postgres/PostGIS + Valkey, which CI provides as
service containers. When those backends aren't reachable (e.g. a local run
without the stack up), the dependent fixtures ``skip`` rather than fail.
"""

import os
from collections.abc import Awaitable, Callable

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DOCKER_ENV", "false")
# HS256 keys should be at least 32 bytes (PyJWT warns on shorter ones).
os.environ.setdefault("SECRET_KEY", "test-only-hs256-signing-key-of-at-least-32-bytes")
# The web client's origin, as a deployment would list it in CORS_ORIGINS.
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
# Photo storage: an S3-compatible server standing in for Cloudflare R2 (see CLAUDE.md).
os.environ.setdefault("STORAGE_ENDPOINT_URL", "http://localhost:58333")
os.environ.setdefault("STORAGE_ACCESS_KEY_ID", "safetrail")
os.environ.setdefault("STORAGE_SECRET_ACCESS_KEY", "safetrail-secret")
os.environ.setdefault("PHOTO_INCOMING_BUCKET", "safetrail-incoming")
os.environ.setdefault("PHOTO_PUBLIC_BUCKET", "safetrail-photos")
os.environ.setdefault("PHOTO_PUBLIC_BASE_URL", "http://localhost:58333/safetrail-photos")

import httpx
import pytest_asyncio
import redis.asyncio as redis
from httpx import ASGITransport
from sqlalchemy import text

import src.models  # noqa: F401 -- registers every model on Base.metadata
from src.database import Base, engine
from src.main import app
from src.settings import settings


@pytest_asyncio.fixture
async def db_schema():
    """Create PostGIS + all tables in the test DB; skip if it's unreachable."""
    import pytest

    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))  # name similarity
            await conn.run_sync(Base.metadata.create_all)
    except Exception as exc:  # noqa: BLE001 -- any connection/setup failure → skip
        pytest.skip(f"test database not available: {exc}")
    yield


@pytest_asyncio.fixture
async def valkey_up():
    """Ensure Valkey is reachable (event publishing needs it); skip otherwise."""
    import pytest

    client = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    try:
        await client.ping()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"valkey not available: {exc}")
    finally:
        await client.aclose()
    yield


@pytest_asyncio.fixture
async def client(db_schema, valkey_up):
    """An httpx client wired to the app in-process (no running server needed)."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def storage():
    """Ensure the photo buckets exist on the S3-compatible test server; skip if it's unreachable."""
    import boto3
    import pytest
    from botocore.config import Config

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["STORAGE_ENDPOINT_URL"],
        aws_access_key_id=os.environ["STORAGE_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["STORAGE_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(
            signature_version="s3v4", s3={"addressing_style": "path"}, connect_timeout=2, retries={"max_attempts": 1}
        ),
    )
    try:
        existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
        for bucket in (os.environ["PHOTO_INCOMING_BUCKET"], os.environ["PHOTO_PUBLIC_BUCKET"]):
            if bucket not in existing:
                s3.create_bucket(Bucket=bucket)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"photo storage not available: {exc}")
    yield s3


@pytest_asyncio.fixture
async def statements():
    """Record the SQL statements the app runs during a test (to prove nested fields batch)."""
    from sqlalchemy import event

    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    yield seen
    event.remove(engine.sync_engine, "before_cursor_execute", record)


class ScriptedChecker:
    """A stand-in Automated Check whose verdict each test chooses."""

    def __init__(self) -> None:
        self.outcome = "APPROVED"
        self.reason: str | None = None
        self.accuses_named_person = False  # what the check says of the text, whatever its verdict
        self.checked_texts: list[str] = []
        self.delay = 0.0
        self.photo_outcome = "APPROVED"
        self.photo_reason: str | None = None
        self.checked_photos: list[bytes] = []
        # The second opinion's verdict (for text and Photos); None: it agrees with the first check.
        self.second: tuple[str, str | None] | None = None
        self.second_opinions_given: list[str | None] = []  # the first check's reason each one was told
        # The look after Reports' verdict; None: unsure, so a Moderator decides.
        self.after: tuple[str, str | None] | None = None
        self.after_reports_given: list[list[str]] = []  # the Report reasons each look was told
        # A second look after Reports, as a second provider gives when the first is unsure (docs/adr/0007).
        self.after_second: tuple[str, str | None] | None = None
        # An async callable run once while the next look is thinking.
        self.while_looking: Callable[[], Awaitable[None]] | None = None

    def after_reports_approves(self, accuses_named_person: bool = False) -> None:
        self.after = ("APPROVED", None)
        self.after_accuses_named_person = accuses_named_person

    def after_reports_rejects(self, reason: str) -> None:
        self.after = ("REJECTED", reason)

    def after_reports_unsure(self, reason: str) -> None:
        self.after = ("NEEDS_REVIEW", reason)

    def after_reports_fails(self) -> None:
        self.after = ("UNAVAILABLE", None)

    def after_reports_looks_twice(self, first: tuple[str, str | None], second: tuple[str, str | None]) -> None:
        self.after, self.after_second = first, second

    async def after_reports(self, text: str, reasons):
        return await self._after(reasons)

    async def after_reports_photo(self, photo: bytes, content_type: str, reasons):
        return await self._after(reasons)

    async def _after(self, reasons):
        from src.models.enums import ModerationStatus
        from src.moderation.checker import CheckUnavailableError, Verdict

        self.after_reports_given.append([str(r) for r in reasons])
        scripted = self.after
        if self.while_looking is not None:
            meanwhile, self.while_looking = self.while_looking, None
            await meanwhile()
        if scripted is None:
            return Verdict(ModerationStatus.NEEDS_REVIEW, "Unscripted: a Moderator decides")
        outcome, reason = scripted
        if outcome == "UNAVAILABLE":
            raise CheckUnavailableError("scripted outage")
        looks = [Verdict(ModerationStatus(outcome), reason, getattr(self, "after_accuses_named_person", False))]
        if self.after_second is not None:
            looks.append(Verdict(ModerationStatus(self.after_second[0]), self.after_second[1]))
        return looks

    def second_opinion_approves(self, accuses_named_person: bool = False) -> None:
        self.second = ("APPROVED", None)
        self.second_accuses_named_person = accuses_named_person

    def second_opinion_rejects(self, reason: str) -> None:
        self.second = ("REJECTED", reason)

    def second_opinion_unsure(self, reason: str) -> None:
        self.second = ("NEEDS_REVIEW", reason)

    def second_opinion_fails(self) -> None:
        self.second = ("UNAVAILABLE", None)

    def approve(self) -> None:
        self.outcome, self.reason = "APPROVED", None

    def reject(self, reason: str) -> None:
        self.outcome, self.reason = "REJECTED", reason

    def needs_review(self, reason: str, accuses_named_person: bool = False) -> None:
        self.outcome, self.reason = "NEEDS_REVIEW", reason
        self.accuses_named_person = accuses_named_person

    def fail(self) -> None:
        self.outcome, self.reason = "UNAVAILABLE", None

    def explode(self) -> None:
        """Fail with an unexpected error rather than CheckUnavailableError."""
        self.outcome, self.reason = "EXPLODE", None

    async def check(self, text: str):
        import asyncio

        from src.models.enums import ModerationStatus
        from src.moderation.checker import CheckUnavailableError, Verdict

        self.checked_texts.append(text)
        await asyncio.sleep(self.delay)
        if self.outcome == "EXPLODE":
            raise RuntimeError("scripted surprise")
        if self.outcome == "UNAVAILABLE":
            raise CheckUnavailableError("scripted outage")
        return Verdict(ModerationStatus(self.outcome), self.reason, self.accuses_named_person)

    async def check_photo(self, photo: bytes, content_type: str):
        import asyncio

        from src.models.enums import ModerationStatus
        from src.moderation.checker import CheckUnavailableError, Verdict

        self.checked_photos.append(photo)
        await asyncio.sleep(self.delay)
        if self.photo_outcome == "UNAVAILABLE":
            raise CheckUnavailableError("scripted outage")
        return Verdict(ModerationStatus(self.photo_outcome), self.photo_reason)

    async def second_opinion(self, text: str, first):
        return self._second(first)

    async def second_opinion_photo(self, photo: bytes, content_type: str, first):
        return self._second(first)

    def _second(self, first):
        from src.models.enums import ModerationStatus
        from src.moderation.checker import CheckUnavailableError, Verdict

        self.second_opinions_given.append(first.reason)
        if self.second is None:
            return first
        outcome, reason = self.second
        if outcome == "UNAVAILABLE":
            raise CheckUnavailableError("scripted outage")
        return Verdict(ModerationStatus(outcome), reason, getattr(self, "second_accuses_named_person", False))


@pytest_asyncio.fixture
async def checker(monkeypatch):
    """Replace the Automated Check with a ScriptedChecker for one test."""
    import src.moderation

    scripted = ScriptedChecker()
    monkeypatch.setattr(src.moderation, "get_checker", lambda: scripted)
    yield scripted
