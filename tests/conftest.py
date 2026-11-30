"""Shared pytest fixtures.

The end-to-end tests run the FastAPI app in-process (via httpx's ASGI
transport) against a real Postgres/PostGIS + Valkey, which CI provides as
service containers. When those backends aren't reachable (e.g. a local run
without the stack up), the dependent fixtures ``skip`` rather than fail.
"""

import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DOCKER_ENV", "false")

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


class ScriptedChecker:
    """A stand-in Automated Check whose verdict each test chooses."""

    def __init__(self) -> None:
        self.outcome = "APPROVED"
        self.reason: str | None = None
        self.checked_texts: list[str] = []
        self.delay = 0.0

    def approve(self) -> None:
        self.outcome, self.reason = "APPROVED", None

    def reject(self, reason: str) -> None:
        self.outcome, self.reason = "REJECTED", reason

    def needs_review(self, reason: str) -> None:
        self.outcome, self.reason = "NEEDS_REVIEW", reason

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
        return Verdict(ModerationStatus(self.outcome), self.reason)


@pytest_asyncio.fixture
async def checker(monkeypatch):
    """Replace the Automated Check with a ScriptedChecker for one test."""
    import src.moderation

    scripted = ScriptedChecker()
    monkeypatch.setattr(src.moderation, "get_checker", lambda: scripted)
    yield scripted
