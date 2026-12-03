"""Moderators: who may restore or remove reported content (see GLOSSARY.md: Moderator)."""

import uuid

import httpx
import pytest

from src.commands.moderators import grant_moderator
from tests.gql import data


async def _sign_up_as(client: httpx.AsyncClient, email: str) -> str:
    d = await data(
        client,
        f'mutation {{ signUp(data: {{name: "Mo", email: "{email}", role: TOURIST, password: "supersecret"}})'
        " { accessToken } }",
    )
    return d["signUp"]["accessToken"]


async def test_the_moderator_command_makes_a_user_a_moderator(client: httpx.AsyncClient):
    email = f"mod_{uuid.uuid4().hex[:10]}@example.com"
    token = await _sign_up_as(client, email)
    before = await data(client, "{ me { isModerator } }", token=token)

    await grant_moderator(email)

    after = await data(client, "{ me { isModerator } }", token=token)
    assert (before["me"]["isModerator"], after["me"]["isModerator"]) == (False, True)


async def test_the_moderator_command_refuses_an_unknown_email(client: httpx.AsyncClient):
    with pytest.raises(ValueError, match="No user with email"):
        await grant_moderator(f"nobody_{uuid.uuid4().hex[:10]}@example.com")
