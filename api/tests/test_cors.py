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
