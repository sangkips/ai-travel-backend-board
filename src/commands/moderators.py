"""Grant the Moderator permission: ``python -m src.commands.moderators <email>`` (``make moderator email=...``).

There is deliberately no API for this, so nobody can make themselves a Moderator.
"""

import asyncio
import sys

from src.database import AsyncSessionLocal
from src.repositories.user_repository import UserRepository


async def grant_moderator(email: str) -> None:
    """Make the user with ``email`` a Moderator; raises ValueError if there is none."""
    async with AsyncSessionLocal() as db:
        users = UserRepository(db)
        user = await users.get_by_email(email)
        if user is None:
            raise ValueError(f"No user with email {email}")
        await users.set_moderator(user, True)


if __name__ == "__main__":
    asyncio.run(grant_moderator(sys.argv[1]))
