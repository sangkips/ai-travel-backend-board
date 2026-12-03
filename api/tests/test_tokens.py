"""Access tokens: a token that has been tampered with, or signed with another key, is never accepted."""

import httpx

from tests.gql import data, sign_up


def _tampered(token: str) -> str:
    """The same token with one character in the middle of its signature changed.

    Not the last character: in base64 its two lowest bits are padding, so some swaps decode the same.
    """
    i = len(token) - 5
    return token[:i] + ("A" if token[i] != "A" else "B") + token[i + 1 :]


async def test_a_tampered_token_is_refused_by_rest(client: httpx.AsyncClient):
    # Regression guard: pins token checking before the JWT library changes.
    token = await sign_up(client)

    resp = await client.post(
        "/api/v1/places",
        json={"name": "Tampered", "lat": -1.5, "lng": 35.1},
        headers={"Authorization": f"Bearer {_tampered(token)}"},
    )

    assert (resp.status_code, resp.json()) == (401, {"detail": "Invalid or expired token"})


async def test_a_token_signed_with_another_key_is_anonymous_in_graphql(client: httpx.AsyncClient):
    # Regression guard: pins token checking before the JWT library changes.
    real = await sign_up(client)
    forged = _forge(_claims(real))  # the real user's claims, so only the wrong key can make `me` null

    d = await data(client, "{ me { id } }", token=forged)

    assert d["me"] is None


def _claims(token: str) -> dict:
    """A token's claims, read without checking its signature."""
    import base64
    import json

    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def _forge(claims: dict) -> str:
    """A well-formed HS256 token carrying ``claims``, signed with a key that isn't the server's."""
    import base64
    import hashlib
    import hmac
    import json

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    signature = hmac.new(b"not-the-server-key", f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{b64(signature)}"
