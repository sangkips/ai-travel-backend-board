import os
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse, urlsplit, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict

AIProvider = Literal["gemini", "openai"]
FallbackProvider = Literal["groq", "cohere"]
GROQ_BASE_URL = "https://api.groq.com/openai/v1"  # OpenAI-compatible


@dataclass(frozen=True)
class ModerationModel:
    """A model the Automated Check asks, and how to reach it (docs/adr/0007)."""

    provider: AIProvider | FallbackProvider
    model: str
    api_key: str
    base_url: str | None = None  # OpenAI-compatible servers other than OpenAI's
    strict_schema: bool = True  # OpenAI-compatible: False for models that follow a schema only best-effort


def get_env_file():
    """Determine which env file to use based on ENVIRONMENT variable."""
    env = os.getenv("ENVIRONMENT", "dev")
    env_files = {
        "dev": ".env.dev",
        "staging": ".env.staging",
        "prod": ".env.prod",
        "test": ".env.test",
    }
    return env_files.get(env, ".env.dev")


def rewrite_host(url: str, docker_host: str, new_host: str = "localhost") -> str:
    """Rewrite the host of a URL when it matches a docker service name.

    Only the host component is replaced; scheme, credentials, port, path, and
    query are preserved. Returns the URL unchanged if the host does not match.
    """
    parsed = urlparse(url)
    if parsed.hostname != docker_host:
        return url

    userinfo = ""
    if parsed.username is not None or parsed.password is not None:
        userinfo = parsed.username or ""
        if parsed.password is not None:
            userinfo += f":{parsed.password}"
        userinfo += "@"

    netloc = f"{userinfo}{new_host}"
    if parsed.port:
        netloc += f":{parsed.port}"

    return urlunparse(parsed._replace(netloc=netloc))


# Public, so only for dev and test: anyone could sign tokens with it.
DEFAULT_SECRET_KEY = "change-me-in-production"
# Keys anyone can read in this repo (the default, and .env.example's placeholder): never for staging/prod.
PUBLIC_SECRET_KEYS = {DEFAULT_SECRET_KEY, "change-me-to-a-long-random-string"}
# HS256 needs a key at least as long as its 32-byte hash (RFC 7518 §3.2).
MIN_SECRET_KEY_BYTES = 32


class Settings(BaseSettings):
    ENVIRONMENT: Literal["dev", "staging", "prod", "test"] = "dev"
    DATABASE_URL: str
    VALKEY_URL: str
    SECRET_KEY: str = DEFAULT_SECRET_KEY  # signs access tokens; staging/prod must set their own

    # Web origins browsers may call the API from, comma-separated (e.g. https://app.example.com).
    # Empty: no cross-origin calls (the web app's dev server proxies instead).
    CORS_ORIGINS: str = ""

    # Automated Check (docs/adr/0002, 0007). "fake" approves everything: dev/test only.
    MODERATION_PROVIDER: Literal["fake"] | AIProvider = "fake"
    MODERATION_MODEL: str | None = None  # a current model id from the provider
    MODERATION_API_KEY: str | None = None
    MODERATION_BASE_URL: str | None = None  # openai only: another OpenAI-compatible server; unset: OpenAI's
    # Second opinions, asked only when the first model is unsure (docs/adr/0006, 0007). Each unset: the first's
    # (the key and base URL only when the provider is the same; another provider needs its own model and key).
    MODERATION_SECOND_OPINION_PROVIDER: AIProvider | None = None
    MODERATION_SECOND_OPINION_MODEL: str | None = None
    MODERATION_SECOND_OPINION_API_KEY: str | None = None
    MODERATION_SECOND_OPINION_BASE_URL: str | None = None
    # Before docs/adr/0007; still read when MODERATION_PROVIDER=gemini and the MODERATION_* ones are unset.
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str | None = None
    GEMINI_SECOND_OPINION_MODEL: str | None = None
    # Fallbacks, asked in order at any stage when a model can't be had (docs/adr/0007), e.g. "groq,cohere".
    MODERATION_FALLBACKS: str = ""
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str | None = None
    GROQ_STRICT_SCHEMA: bool = False  # strict JSON schemas work on some Groq models only (e.g. gpt-oss)
    COHERE_API_KEY: str | None = None
    COHERE_MODEL: str | None = None  # a vision model (e.g. Command A Vision) can judge Photos too

    # Photo storage: Cloudflare R2 in production, any S3-compatible server locally.
    # Uploads land in the private incoming bucket; only Approved, cleaned Photos
    # reach the public bucket, served from PHOTO_PUBLIC_BASE_URL.
    STORAGE_ENDPOINT_URL: str
    STORAGE_ACCESS_KEY_ID: str
    STORAGE_SECRET_ACCESS_KEY: str
    PHOTO_INCOMING_BUCKET: str
    PHOTO_PUBLIC_BUCKET: str
    PHOTO_PUBLIC_BASE_URL: str

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Rewrite docker service hostnames to localhost when not in Docker,
        # so the same env files work both in docker-compose and on the host.
        if os.getenv("DOCKER_ENV") != "true":
            self.DATABASE_URL = rewrite_host(self.DATABASE_URL, "postgres")
            self.VALKEY_URL = rewrite_host(self.VALKEY_URL, "valkey")
        too_weak = self.SECRET_KEY in PUBLIC_SECRET_KEYS or len(self.SECRET_KEY.encode()) < MIN_SECRET_KEY_BYTES
        if self.ENVIRONMENT in ("staging", "prod") and too_weak:
            raise ValueError(
                f"SECRET_KEY must be a random value of at least {MIN_SECRET_KEY_BYTES} bytes in staging and prod"
                " (openssl rand -hex 32)"
            )
        self.cors_origins  # noqa: B018  (refuse a malformed CORS_ORIGINS at startup, with a clear message)
        if self.MODERATION_PROVIDER == "fake" and self.ENVIRONMENT in ("staging", "prod"):
            raise ValueError("MODERATION_PROVIDER=fake approves everything; set gemini or openai in staging/prod")
        if self.MODERATION_PROVIDER != "fake":
            self.moderation_models  # noqa: B018  (refuse an incomplete one at startup, with a clear message)
            self.moderation_fallbacks  # noqa: B018

    @property
    def moderation_models(self) -> tuple[ModerationModel, ModerationModel]:
        """The models the Automated Check asks first, and for second opinions (the same model if none is set)."""
        provider = self.MODERATION_PROVIDER
        if provider == "fake":
            raise ValueError("MODERATION_PROVIDER=fake asks no model")
        legacy = provider == "gemini"
        model = self.MODERATION_MODEL or (self.GEMINI_MODEL if legacy else None)
        api_key = self.MODERATION_API_KEY or (self.GEMINI_API_KEY if legacy else None)
        if not (model and api_key):
            raise ValueError(f"MODERATION_PROVIDER={provider} needs MODERATION_MODEL and MODERATION_API_KEY")
        for name, url, its_provider in (
            ("MODERATION_BASE_URL", self.MODERATION_BASE_URL, provider),
            (
                "MODERATION_SECOND_OPINION_BASE_URL",
                self.MODERATION_SECOND_OPINION_BASE_URL,
                self.MODERATION_SECOND_OPINION_PROVIDER or provider,
            ),
        ):
            if url and its_provider == "gemini":
                raise ValueError(f"{name} is for openai (OpenAI-compatible servers): Gemini would ignore it")
        first = ModerationModel(provider, model, api_key, self.MODERATION_BASE_URL)

        second_provider = self.MODERATION_SECOND_OPINION_PROVIDER or provider
        second_model = self.MODERATION_SECOND_OPINION_MODEL or (self.GEMINI_SECOND_OPINION_MODEL if legacy else None)
        second_base_url = self.MODERATION_SECOND_OPINION_BASE_URL
        if second_provider == provider and second_base_url in (None, self.MODERATION_BASE_URL):
            # The same server: its model and key are the defaults.
            return first, ModerationModel(
                provider,
                second_model or model,
                self.MODERATION_SECOND_OPINION_API_KEY or api_key,
                self.MODERATION_BASE_URL,
            )
        # Another server: never send it the first's key (nor assume it serves the first's model).
        if not (self.MODERATION_SECOND_OPINION_MODEL and self.MODERATION_SECOND_OPINION_API_KEY):
            raise ValueError(
                "A second opinion from another provider or server needs MODERATION_SECOND_OPINION_MODEL"
                " and MODERATION_SECOND_OPINION_API_KEY"
            )
        second = ModerationModel(
            second_provider,
            self.MODERATION_SECOND_OPINION_MODEL,
            self.MODERATION_SECOND_OPINION_API_KEY,
            second_base_url,
        )
        return first, second

    @property
    def moderation_fallbacks(self) -> list[ModerationModel]:
        """The models asked, in order, when one can't be had: ``MODERATION_FALLBACKS``, e.g. "groq,cohere"."""
        fallbacks = []
        for name in (n.strip() for n in self.MODERATION_FALLBACKS.split(",") if n.strip()):
            if name == "groq":
                model, api_key = self.GROQ_MODEL, self.GROQ_API_KEY
            elif name == "cohere":
                model, api_key = self.COHERE_MODEL, self.COHERE_API_KEY
            else:
                raise ValueError(f"MODERATION_FALLBACKS: unknown provider {name!r} (groq, cohere)")
            if not (model and api_key):
                raise ValueError(f"MODERATION_FALLBACKS={name} needs {name.upper()}_MODEL and {name.upper()}_API_KEY")
            if name == "groq":
                fallbacks.append(ModerationModel("groq", model, api_key, GROQ_BASE_URL, self.GROQ_STRICT_SCHEMA))
            else:
                fallbacks.append(ModerationModel("cohere", model, api_key))
        return fallbacks

    @property
    def cors_origins(self) -> list[str]:
        """CORS_ORIGINS as a list of web origins (also the WebSocket origins allowed to open subscriptions)."""
        return [_web_origin(entry.strip()) for entry in self.CORS_ORIGINS.split(",") if entry.strip()]

    model_config = SettingsConfigDict(
        env_file=get_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,  # `NAME=` (as .env.example lists optional ones) means unset, not ""
    )


def _web_origin(entry: str) -> str:
    """``scheme://host[:port]`` from a CORS_ORIGINS entry (a trailing slash is dropped), or "*"; else ValueError."""
    if entry == "*":
        return entry
    parts = urlsplit(entry)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/") or parts.query:
        raise ValueError(
            f"CORS_ORIGINS lists web origins (scheme://host[:port], no path), comma-separated: not {entry!r}"
        )
    return f"{parts.scheme}://{parts.netloc}"


settings = Settings()
