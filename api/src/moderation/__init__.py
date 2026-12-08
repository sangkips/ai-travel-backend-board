"""Automated Check providers. Call ``get_checker()`` through this module so tests can replace it."""

from functools import cache

from src.moderation.adapter import ModelAdapter
from src.moderation.checker import ContentChecker
from src.settings import ModerationModel, settings

# One request's timeout; a stage (with its fallbacks) gets ModelChecker's stage_seconds, two of which fit inside
# ModerationService.CHECK_LEASE.
_TIMEOUT_SECONDS = 60


@cache
def _configured_checker() -> ContentChecker:
    if settings.MODERATION_PROVIDER == "fake":
        from src.moderation.fake import ApproveEverything

        return ApproveEverything()

    from src.moderation.model_checker import Judge, ModelChecker

    first, second = settings.moderation_models
    first_adapter = _adapter(first)
    reaches_the_same = (second.provider, second.api_key, second.base_url) == (
        first.provider,
        first.api_key,
        first.base_url,
    )
    second_adapter = first_adapter if reaches_the_same else _adapter(second)
    fallbacks = [Judge(_adapter(fallback), fallback.model) for fallback in settings.moderation_fallbacks]
    return ModelChecker(Judge(first_adapter, first.model), Judge(second_adapter, second.model), fallbacks)


def _adapter(model: ModerationModel) -> ModelAdapter:
    if model.provider == "gemini":
        from google import genai
        from google.genai import types

        from src.moderation.gemini import GeminiAdapter

        options = types.HttpOptions(timeout=_TIMEOUT_SECONDS * 1000)
        return GeminiAdapter(genai.Client(api_key=model.api_key, http_options=options))

    if model.provider == "cohere":
        import httpx

        from src.moderation.cohere import CohereAdapter

        headers = {"Authorization": f"Bearer {model.api_key}"}
        client = httpx.AsyncClient(base_url="https://api.cohere.com", headers=headers, timeout=_TIMEOUT_SECONDS)
        return CohereAdapter(client)

    from openai import AsyncOpenAI

    from src.moderation.openai_compatible import OpenAIAdapter

    # No retries: a failed check is retried by the worker, with backoff (docs/adr/0003); fallbacks are asked meanwhile.
    client = AsyncOpenAI(api_key=model.api_key, base_url=model.base_url, timeout=_TIMEOUT_SECONDS, max_retries=0)
    return OpenAIAdapter(client, strict=model.strict_schema)  # openai and groq


def get_checker() -> ContentChecker:
    """Return the configured Automated Check."""
    return _configured_checker()
