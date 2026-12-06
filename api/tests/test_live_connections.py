"""Live updates (GraphQL subscriptions) hold no database connection while they wait for the next event.

Strawberry builds a WebSocket's context, including its database session, once for the whole connection. A
subscription field that needs the database (``placeName`` here) checks a connection out of the pool; if it
stayed checked out until the visitor closed the tab, a handful of open tabs would exhaust the pool for
every other request.
"""

import asyncio
import uuid
from collections.abc import AsyncGenerator

import httpx
import redis.asyncio as redis
from sqlalchemy import text
from strawberry.types import ExecutionResult

from src.database import AsyncSessionLocal, engine
from src.graphql.context import make_context
from src.graphql.schema import schema
from src.services.auth_service import decode_token
from src.settings import settings
from tests.gql import create_place, review, sign_up
from tests.ws import live_socket


async def subscribe(context: dict, query: str) -> AsyncGenerator:
    """Start a subscription as the server does; a rejected one fails here with its GraphQL errors."""
    stream = await schema.subscribe(query, context_value=context)
    assert not isinstance(stream, ExecutionResult), stream.errors
    assert isinstance(stream, AsyncGenerator)
    return stream


async def test_a_live_update_gives_its_database_connection_back_while_waiting_for_the_next(
    client: httpx.AsyncClient,
):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    user = {"user_id": uuid.UUID(decode_token(discoverer)["sub"]), "role": "TOURIST"}

    # What the server does for one WebSocket: one context (and session) for the connection's lifetime.
    db = AsyncSessionLocal()
    valkey = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    context = make_context(db, user, valkey)  # what the server builds for one WebSocket
    stream = await subscribe(context, "subscription { reviewAddedToMyPlace { id placeName } }")
    first = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.3)  # subscribed to Valkey
    waiting = None
    try:
        await review(client, await sign_up(client), place_id, safety=4)  # no text: Approved at once, published
        event = await asyncio.wait_for(first, timeout=5)
        assert not event.errors, event.errors
        assert event.data is not None
        assert event.data["reviewAddedToMyPlace"]["placeName"]  # resolved from the database

        waiting = asyncio.ensure_future(anext(stream))  # as the server: wait for the next
        await asyncio.sleep(0.2)

        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]

        # Regression guard: the session opens a connection again for a later event that needs one.
        await review(client, await sign_up(client), place_id, safety=5)
        second = await asyncio.wait_for(waiting, timeout=5)
        assert not second.errors, second.errors
        assert second.data is not None
        assert second.data["reviewAddedToMyPlace"]["placeName"]
    finally:
        tasks = [task for task in (first, waiting) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await stream.aclose()
        await db.close()
        await valkey.aclose()


async def test_a_live_safety_label_alert_gives_its_connection_back_too(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): placeSecurityAlert's Place has database fields too (childPlaces).
    token = await sign_up(client)
    place_id = await create_place(client, token)
    for _ in range(2):
        await review(client, await sign_up(client), place_id, safety=5)
    user = {"user_id": uuid.UUID(decode_token(token)["sub"]), "role": "TOURIST"}
    db = AsyncSessionLocal()
    valkey = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    context = make_context(db, user, valkey)  # what the server builds for one WebSocket
    stream = await subscribe(
        context, f'subscription {{ placeSecurityAlert(placeId: "{place_id}") {{ safetyLabel childPlaces {{ id }} }} }}'
    )
    first = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.3)
    waiting = None
    try:
        await review(client, await sign_up(client), place_id, safety=5)  # third rating: UNRATED → SAFE
        event = await asyncio.wait_for(first, timeout=5)
        assert not event.errors, event.errors
        assert event.data == {"placeSecurityAlert": {"safetyLabel": "SAFE", "childPlaces": []}}

        waiting = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0.2)

        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    finally:
        tasks = [task for task in (first, waiting) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await stream.aclose()
        await db.close()
        await valkey.aclose()


async def test_a_live_update_leaves_the_connection_s_shared_session_alone(client: httpx.AsyncClient):
    # A mutation sent over the same WebSocket shares the context's session: an event must not end its work.
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    user = {"user_id": uuid.UUID(decode_token(discoverer)["sub"]), "role": "TOURIST"}
    db = AsyncSessionLocal()
    valkey = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    context = make_context(db, user, valkey)  # what the server builds for one WebSocket
    stream = await subscribe(context, "subscription { reviewAddedToMyPlace { id placeName } }")
    first = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.3)
    waiting = None
    try:
        await db.execute(text("SELECT 1"))  # another operation on the socket is mid-transaction
        await review(client, await sign_up(client), place_id, safety=4)
        event = await asyncio.wait_for(first, timeout=5)
        assert not event.errors, event.errors
        waiting = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0.2)

        assert db.in_transaction()  # still that operation's, not rolled back by the event
    finally:
        tasks = [task for task in (first, waiting) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await stream.aclose()
        await db.close()
        await valkey.aclose()


async def test_a_live_update_stopped_after_an_event_gives_its_connection_back(client: httpx.AsyncClient):
    # The client unsubscribes (or disconnects) right after an event: the generator is closed at its yield.
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    user = {"user_id": uuid.UUID(decode_token(discoverer)["sub"]), "role": "TOURIST"}
    db = AsyncSessionLocal()
    valkey = redis.from_url(settings.VALKEY_URL, decode_responses=True)
    context = make_context(db, user, valkey)  # what the server builds for one WebSocket
    stream = await subscribe(context, "subscription { reviewAddedToMyPlace { id placeName } }")
    first = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.3)
    try:
        await review(client, await sign_up(client), place_id, safety=4)
        event = await asyncio.wait_for(first, timeout=5)
        assert not event.errors, event.errors

        await stream.aclose()  # the socket stays open for its other operations

        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    finally:
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        await db.close()
        await valkey.aclose()


async def test_a_live_update_over_the_real_websocket_gives_its_connection_back(client: httpx.AsyncClient):
    discoverer = await sign_up(client)
    place_id = await create_place(client, discoverer)
    async with live_socket(discoverer) as socket:
        await socket.subscribe("1", "subscription { reviewAddedToMyPlace { id placeName } }")
        await asyncio.sleep(0.3)  # subscribed to Valkey
        await review(client, await sign_up(client), place_id, safety=4)  # no text: Approved at once, published
        event = await socket.receive()
        assert event["type"] == "next", event
        assert event["payload"]["data"]["reviewAddedToMyPlace"]["placeName"]  # resolved from the database
        await asyncio.sleep(0.2)

        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
