import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base

from src.settings import settings

# Create base class for models
Base = declarative_base()

engine: AsyncEngine = create_async_engine(settings.DATABASE_URL, echo=True)


class SerializedAsyncSession(AsyncSession):
    """An AsyncSession whose database operations run one at a time.

    GraphQL resolves sibling fields concurrently and they share the request's
    session, which SQLAlchemy forbids using concurrently. Queuing the
    operations keeps one connection per request instead of opening more.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._operation_lock = asyncio.Lock()

    async def execute(self, *args: Any, **kwargs: Any) -> Any:  # pyright: ignore[reportIncompatibleMethodOverride]
        async with self._operation_lock:
            return await super().execute(*args, **kwargs)

    async def commit(self) -> None:
        async with self._operation_lock:
            await super().commit()

    async def rollback(self) -> None:
        async with self._operation_lock:
            await super().rollback()

    async def flush(self, *args: Any, **kwargs: Any) -> None:
        async with self._operation_lock:
            await super().flush(*args, **kwargs)

    async def refresh(self, *args: Any, **kwargs: Any) -> None:
        async with self._operation_lock:
            await super().refresh(*args, **kwargs)


AsyncSessionLocal = async_sessionmaker(engine, class_=SerializedAsyncSession, expire_on_commit=False)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
