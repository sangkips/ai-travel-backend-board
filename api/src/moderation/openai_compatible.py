"""The Automated Check's adapter for OpenAI's Chat Completions API and servers that copy it (docs/adr/0007)."""

import base64

import openai
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionContentPartParam, ChatCompletionMessageParam

from src.moderation.adapter import Filtered, Image, Part
from src.moderation.checker import CheckUnavailableError


class OpenAIAdapter:
    """Asks OpenAI-compatible models for JSON in a schema, at their default temperature.

    Reasoning models refuse any other temperature; the strict schema keeps replies in shape whatever it is.
    """

    def __init__(self, client: AsyncOpenAI) -> None:
        self._client = client
        # Servers that copy OpenAI's API filter differently: each is a provider of its own.
        self.provider = f"openai:{client.base_url}"

    async def judge(self, model: str, rules: str, parts: list[Part], schema: dict) -> str | None | Filtered:
        """Return the model's reply, or ``Filtered()``; raise CheckUnavailableError if it can't be had."""
        try:
            response = await self._client.chat.completions.create(
                model=model,
                messages=_messages(rules, parts),
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "verdict", "schema": _strict(schema), "strict": True},
                },
            )
        except (openai.APIError, TimeoutError) as exc:  # the SDK wraps transport errors in APIConnectionError
            raise CheckUnavailableError(f"OpenAI-compatible request to {model} failed: {exc}") from exc

        if not response.choices:
            return None  # read as an unusable reply: try again later
        choice = response.choices[0]
        # Azure-style servers cut a reply off with "content_filter"; OpenAI's own models refuse instead.
        if choice.finish_reason == "content_filter" or choice.message.refusal:
            return Filtered()
        return choice.message.content


def _messages(rules: str, parts: list[Part]) -> list[ChatCompletionMessageParam]:
    match parts:
        case [str() as text]:
            return [{"role": "system", "content": rules}, {"role": "user", "content": text}]
        case _:
            return [{"role": "system", "content": rules}, {"role": "user", "content": [_part(p) for p in parts]}]


def _part(part: Part) -> ChatCompletionContentPartParam:
    if isinstance(part, Image):
        url = f"data:{part.content_type};base64,{base64.b64encode(part.data).decode()}"
        return {"type": "image_url", "image_url": {"url": url}}
    return {"type": "text", "text": part}


def _strict(schema: dict) -> dict:
    """``schema`` as strict structured outputs need it: all properties required (nullable ones may be null)."""
    return {**schema, "required": list(schema["properties"]), "additionalProperties": False}
