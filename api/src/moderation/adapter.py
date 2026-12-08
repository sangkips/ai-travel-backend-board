"""What the Automated Check needs from a model provider; one adapter per provider (docs/adr/0007)."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Image:
    """A Photo sent to the model: its cleaned, downscaled copy."""

    data: bytes
    content_type: str


type Part = str | Image


@dataclass(frozen=True)
class Filtered:
    """The provider's own safety filter blocked the request or cut the reply off: a person decides, not the filter."""


class ModelAdapter(Protocol):
    """Sends one request to a provider's model and returns its reply."""

    provider: str  # e.g. "gemini", or "openai:<base URL>": the same provider and model share one safety filter

    async def judge(self, model: str, rules: str, parts: list[Part], schema: dict) -> str | None | Filtered:
        """Ask ``model`` to judge ``parts`` under ``rules`` (its system instruction), replying JSON in ``schema``.

        Return the reply's text, or ``Filtered()``; raise CheckUnavailableError if the provider can't be had.
        """
        ...
