"""Browsers may call the API only from the web origins listed in CORS_ORIGINS (http://localhost:5173 in tests)."""

import httpx


async def preflight(client: httpx.AsyncClient, origin: str) -> httpx.Response:
    """What a browser sends before a cross-origin GraphQL POST."""
    return await client.options(
        "/graphql",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


async def test_a_listed_web_origin_may_call_graphql(client: httpx.AsyncClient):
    resp = await preflight(client, "http://localhost:5173")

    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "authorization" in resp.headers.get("access-control-allow-headers", "").lower()


async def test_any_other_origin_is_not_allowed(client: httpx.AsyncClient):
    resp = await preflight(client, "https://evil.example")

    assert "access-control-allow-origin" not in resp.headers


def open_live_connection(origin: str) -> dict:
    """Open a GraphQL WebSocket (subscriptions) from a browser page on ``origin``; returns the server's reply.

    TestClient runs the app in its own thread and event loop, which the shared engine must never see
    (pytest.ini): this only connects and initialises, so no SQL runs (the context's session stays unused).
    """
    from fastapi.testclient import TestClient

    from src.main import app

    with (
        TestClient(app) as http,
        http.websocket_connect("/graphql", subprotocols=["graphql-transport-ws"], headers={"Origin": origin}) as ws,
    ):
        ws.send_json({"type": "connection_init", "payload": {}})
        return ws.receive_json()


def test_a_listed_web_origin_may_open_live_subscriptions():
    assert open_live_connection("http://localhost:5173") == {"type": "connection_ack"}


# Regression guard (mutation-verified with allowed_origins=["*"]): other pages may not use a visitor's token live.
def test_any_other_origin_may_not_open_live_subscriptions():
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        open_live_connection("https://evil.example")
