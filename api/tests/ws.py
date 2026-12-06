"""A graphql-transport-ws client for the app's real ``/graphql`` WebSocket, run in the test's event loop.

Starlette's TestClient runs the app in a loop of its own, which the module-global SQLAlchemy engine can't
share; this drives the ASGI app directly instead, so subscriptions go through the same router, context
getter and protocol handler as in production.
"""

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from starlette.types import Message

from src.main import app


class LiveSocket:
    """One open graphql-transport-ws connection."""

    def __init__(self) -> None:
        self._to_app: asyncio.Queue[Message] = asyncio.Queue()
        self._from_app: asyncio.Queue[Message] = asyncio.Queue()

    async def _receive(self) -> Message:
        return await self._to_app.get()

    async def _send(self, message: Message) -> None:
        await self._from_app.put(message)

    async def send(self, payload: dict[str, Any]) -> None:
        """Send one protocol message."""
        await self._to_app.put({"type": "websocket.receive", "text": json.dumps(payload)})

    async def receive(self, timeout: float = 5) -> dict[str, Any]:
        """The next protocol message from the server."""
        while True:
            message = await asyncio.wait_for(self._from_app.get(), timeout)
            if message["type"] == "websocket.send":
                return json.loads(message["text"])
            if message["type"] == "websocket.close":
                raise ConnectionError(f"closed: {message.get('code')} {message.get('reason')}")

    async def subscribe(self, operation_id: str, query: str) -> None:
        """Start a subscription."""
        await self.send({"id": operation_id, "type": "subscribe", "payload": {"query": query}})


@asynccontextmanager
async def live_socket(token: str | None = None):
    """Open ``/graphql`` as a browser would, signed in with ``token`` in ``connection_init``; close it after."""
    socket = LiveSocket()
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "scheme": "ws",
        "path": "/graphql",
        "raw_path": b"/graphql",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver"), (b"sec-websocket-protocol", b"graphql-transport-ws")],
        "subprotocols": ["graphql-transport-ws"],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "state": {},
    }
    server = asyncio.ensure_future(app(scope, socket._receive, socket._send))
    try:
        await socket._to_app.put({"type": "websocket.connect"})
        accepted = await asyncio.wait_for(socket._from_app.get(), 5)
        assert accepted["type"] == "websocket.accept", accepted
        await socket.send({"type": "connection_init", "payload": {"Authorization": f"Bearer {token}"} if token else {}})
        assert (await socket.receive())["type"] == "connection_ack"
        yield socket
    finally:
        await socket._to_app.put({"type": "websocket.disconnect", "code": 1000})
        try:
            await asyncio.wait_for(server, 5)
        except TimeoutError:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)
