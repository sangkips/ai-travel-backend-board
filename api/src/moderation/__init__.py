"""Automated Check providers. Call ``get_checker()`` through this module so tests can replace it."""

from functools import cache

from src.moderation.checker import ContentChecker
from src.settings import settings


@cache
def _configured_checker() -> ContentChecker:
    if settings.MODERATION_PROVIDER == "gemini":
        from google import genai
        from google.genai import types

        from src.moderation.gemini import gemini_checker

        # Both are enforced by Settings when the provider is gemini.
        assert settings.GEMINI_API_KEY
        assert settings.GEMINI_MODEL
        # Requests must finish well inside the check lease (ModerationService.CHECK_LEASE).
        client = genai.Client(api_key=settings.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=60_000))
        return gemini_checker(client, settings.GEMINI_MODEL, second_opinion_model=settings.GEMINI_SECOND_OPINION_MODEL)

    from src.moderation.fake import ApproveEverything

    return ApproveEverything()


def get_checker() -> ContentChecker:
    """Return the configured Automated Check."""
    return _configured_checker()
