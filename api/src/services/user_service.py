"""What the API shows about users to others."""

import uuid

from src.repositories.user_repository import UserRepository


def signature(name: str) -> str:
    """How a user signs public work: first name and last initial ("Amina Otieno" → "Amina O.")."""
    words = name.split()
    if len(words) < 2:
        return name.strip()
    return f"{words[0]} {words[-1][0].upper()}."


class UserService:
    """Public facts about users, such as the name a Review is signed with."""

    def __init__(self, users: UserRepository) -> None:
        self._users = users

    async def signatures(self, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """The signature of each user that still exists, by id (never their full name: Reviews are public)."""
        names = await self._users.names_of(list(set(user_ids)))
        return {user_id: signature(name) for user_id, name in names.items()}
