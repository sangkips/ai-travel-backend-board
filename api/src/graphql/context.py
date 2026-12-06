"""GraphQL request context factory.

Injects the database session and authenticated user (if any) into every
GraphQL resolver via ``info.context``. Resolvers access them as:

    db: AsyncSession = info.context["db"]
    user: dict | None = info.context["current_user"]  # None if unauthenticated
    loaders: PlaceLoaders = info.context["place_loaders"]  # for nested place fields
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

import redis.asyncio as redis
from fastapi import Depends
from jwt import PyJWTError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import HTTPConnection
from strawberry.fastapi import BaseContext

from src.database import AsyncSessionLocal, get_db
from src.graphql.loaders import PlaceLoaders
from src.services.auth_service import decode_token
from src.valkey_client import get_valkey


def _user_from_token(token: str) -> dict | None:
    """Decode a bearer token into ``{"user_id", "role"}`` or ``None``."""
    if not token:
        return None
    try:
        payload = decode_token(token)
        return {"user_id": uuid.UUID(payload["sub"]), "role": payload["role"]}
    except (PyJWTError, KeyError, ValueError):
        return None


async def get_graphql_context(
    request: HTTPConnection,
    db: AsyncSession = Depends(get_db),
    valkey: redis.Redis = Depends(get_valkey),
) -> "GraphQLContext":
    """Build the context passed to every Strawberry resolver.

    Authentication is optional at the context level: if a valid ``Bearer``
    token is present it is decoded into ``current_user``; otherwise that key is
    ``None``. Individual resolvers that require auth call ``require_auth`` (see
    below). An invalid/expired token is treated as unauthenticated rather than
    an error, so public resolvers still work.
    """
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    current_user = _user_from_token(token) if scheme.lower() == "bearer" else None
    return make_context(db, current_user, valkey)


# The session and loaders of the live event being resolved in this task, if any (see ``event_session``).
_event_scope: ContextVar[dict[str, Any] | None] = ContextVar("graphql_event_scope", default=None)


class GraphQLContext(BaseContext, dict):
    """The context resolvers get. While a live event is resolved, ``db`` and ``place_loaders`` are its own.

    It is a Strawberry ``BaseContext`` so the FastAPI router uses it as it is: a plain dict would be copied
    into a new one, losing the lookups below.

    A WebSocket keeps one context for as long as it's open, shared by every operation on it (each runs in
    its own task). A live event's fields use a short-lived session of their own instead, set for that task
    only, so they never hold the shared session's connection between events, nor touch work another
    operation on the socket has in progress.
    """

    def __init__(self, **values: Any) -> None:
        """The context's values, as for ``dict``."""
        BaseContext.__init__(self)
        dict.__init__(self, values)

    def __getitem__(self, key: str) -> Any:
        """The live event's own value for ``key`` while one is resolved, else the context's."""
        scope = _event_scope.get()
        if scope is not None and key in scope:
            return scope[key]
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


def make_context(db: AsyncSession, current_user: dict | None, valkey: redis.Redis) -> GraphQLContext:
    """The context for one HTTP request, or for one WebSocket for as long as it's open."""
    return GraphQLContext(
        db=db,
        current_user=current_user,
        valkey=valkey,
        place_loaders=PlaceLoaders(db, current_user["user_id"] if current_user else None),
    )


@asynccontextmanager
async def event_session(context: dict) -> AsyncIterator[None]:
    """A session (and loaders) of its own for resolving one live event, closed when the event is done.

    Wrap a subscription's ``yield`` in it: the code after ``yield`` runs once the event's fields are resolved
    and sent, or when the subscription is closed at the ``yield``; either way the session closes and its
    connection goes back to the pool.
    """
    user = user_from_context(context)
    async with AsyncSessionLocal() as db:
        token = _event_scope.set({"db": db, "place_loaders": PlaceLoaders(db, user["user_id"] if user else None)})
        try:
            yield
        finally:
            try:
                _event_scope.reset(token)
            except ValueError:  # closed from another task's context: just clear it there
                _event_scope.set(None)


def user_from_context(context: dict) -> dict | None:
    """Resolve the authenticated user for any operation type.

    Queries/mutations carry auth in the HTTP ``Authorization`` header (already
    decoded into ``current_user``). WebSocket subscriptions can't set headers,
    so clients send the token in the ``connection_init`` payload, which
    Strawberry exposes as ``context["connection_params"]``. Accepts either an
    ``Authorization: Bearer <t>`` entry or a bare ``token`` key.
    """
    if context.get("current_user"):
        return context["current_user"]
    params = context.get("connection_params") or {}
    auth = params.get("Authorization") or params.get("authorization") or ""
    token = auth.removeprefix("Bearer ").removeprefix("bearer ").strip()
    return _user_from_token(token or params.get("token", ""))


def require_auth(context: dict) -> dict:
    """Extract current_user from context; raise ValueError if not authenticated.

    Usage inside a resolver:
        user = require_auth(info.context)
    """
    user = context.get("current_user")
    if user is None:
        raise ValueError("Authentication required")
    return user
