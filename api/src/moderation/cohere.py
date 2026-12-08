"""The Automated Check's adapter for Cohere's v2 Chat API, over plain HTTP (docs/adr/0007)."""

import base64

import httpx

from src.moderation.adapter import Filtered, Image, Part
from src.moderation.checker import CheckUnavailableError

# Cohere's only documented content block: "a request or response contains a deny-listed token".
_DENY_LISTED = 498
# Cohere's JSON mode needs the message to ask for JSON, or the reply may run on and on.
_ASK_FOR_JSON = "\n\nReply with a JSON object only."


class CohereAdapter:
    """Asks Cohere models for JSON in a schema."""

    provider = "cohere"

    def __init__(self, client: httpx.AsyncClient) -> None:
        """``client``: base URL https://api.cohere.com, with the API key as its bearer token."""
        self._client = client

    async def judge(self, model: str, rules: str, parts: list[Part], schema: dict) -> str | None | Filtered:
        """Return Cohere's reply, or ``Filtered()``; raise CheckUnavailableError if it can't be had."""
        try:
            response = await self._client.post(
                "/v2/chat",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": rules + _ASK_FOR_JSON},
                        {"role": "user", "content": _content(parts)},
                    ],
                    "response_format": {"type": "json_object", "json_schema": _plain(schema)},
                    "temperature": 0,
                },
            )
            if response.status_code == _DENY_LISTED:
                return Filtered()
            response.raise_for_status()
        except httpx.HTTPError as exc:  # status errors, lost connections and timeouts alike
            raise CheckUnavailableError(f"Cohere request to {model} failed: {exc}") from exc
        try:
            reply = response.json()
        except ValueError as exc:
            raise CheckUnavailableError(f"Cohere's {model} sent a reply that isn't JSON") from exc
        if not isinstance(reply, dict):
            return None  # read as an unusable reply, tried again later
        if reply.get("finish_reason") in ("ERROR", "TIMEOUT"):
            raise CheckUnavailableError(f"Cohere's {model} stopped with {reply['finish_reason']}")
        return _text(reply)  # None: read as an unusable reply, tried again later


def _text(reply: dict) -> str | None:
    """The reply's first text block (``message.content[n].text``), if it has the documented shape."""
    message = reply.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            return block["text"]
    return None


def _plain(schema: dict) -> dict:
    """``schema`` with nullable types (["string", "null"]) made plain, which Cohere documents; empty means none."""
    properties = {
        name: {**spec, "type": next(t for t in spec["type"] if t != "null")} if isinstance(spec["type"], list) else spec
        for name, spec in schema["properties"].items()
    }
    return {**schema, "properties": properties}


def _content(parts: list[Part]) -> str | list[dict]:
    match parts:
        case [str() as text]:
            return text
        case _:
            return [_part(p) for p in parts]


def _part(part: Part) -> dict:
    if isinstance(part, Image):
        url = f"data:{part.content_type};base64,{base64.b64encode(part.data).decode()}"
        return {"type": "image_url", "image_url": {"url": url}}
    return {"type": "text", "text": part}
