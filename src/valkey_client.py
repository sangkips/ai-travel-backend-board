from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis

from src.settings import settings

# VALKEY_URL = os.getenv('VALKEY_URL', 'redis://localhost:6379/0')


async def get_valkey():
    client = redis.from_url(settings.VALKEY_URL, decode_responses=True)

    try:
        yield client

    finally:
        await client.aclose()


@asynccontextmanager
async def open_valkey() -> AsyncIterator[redis.Redis]:
    """Open a Valkey client outside a request (e.g. in a worker task)."""
    client = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()
