"""The Automated Check's adapter for Google's Gemini API (the ``google-genai`` SDK).

Free-tier inputs (review text and Photos) may be used by Google to improve its products, so the free
tier is for dev/staging only (docs/adr/0002).
"""

import httpx
from google import genai
from google.genai import errors, types

from src.moderation.adapter import Filtered, Image, Part
from src.moderation.checker import CheckUnavailableError
from src.moderation.model_checker import Judge, ModelChecker

# Finish reasons meaning the provider's own filters cut the reply off.
_FILTERED = {
    types.FinishReason.SAFETY,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.SPII,
}


class GeminiAdapter:
    """Asks Gemini models, for JSON in a schema, at temperature 0."""

    provider = "gemini"

    def __init__(self, client: genai.Client) -> None:
        self._client = client

    async def judge(self, model: str, rules: str, parts: list[Part], schema: dict) -> str | None | Filtered:
        """Return Gemini's reply, or ``Filtered()``; raise CheckUnavailableError if Gemini can't be had."""
        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=_contents(parts),
                config=types.GenerateContentConfig(
                    system_instruction=rules,
                    response_mime_type="application/json",
                    response_json_schema=schema,
                    temperature=0,
                ),
            )
        except (errors.APIError, httpx.HTTPError, TimeoutError) as exc:
            raise CheckUnavailableError(f"Gemini request to {model} failed: {exc}") from exc

        if response.prompt_feedback and response.prompt_feedback.block_reason:
            return Filtered()
        if response.candidates and response.candidates[0].finish_reason in _FILTERED:
            return Filtered()
        return response.text


def gemini_checker(client: genai.Client, model: str, second_opinion_model: str | None = None) -> ModelChecker:
    """The Automated Check by Gemini: ``model`` first, ``second_opinion_model`` (unset: ``model``) for second looks."""
    adapter = GeminiAdapter(client)
    return ModelChecker(Judge(adapter, model), Judge(adapter, second_opinion_model or model))


def _contents(parts: list[Part]) -> types.ContentListUnion:
    match parts:
        case [str() as text]:
            return text
        case _:
            return [
                types.Part.from_bytes(data=p.data, mime_type=p.content_type)
                if isinstance(p, Image)
                else types.Part.from_text(text=p)
                for p in parts
            ]
