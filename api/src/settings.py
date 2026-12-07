import os
from typing import Literal
from urllib.parse import urlparse, urlsplit, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Automated Check (docs/adr/0002). "fake" approves everything: dev/test only.
    MODERATION_PROVIDER: Literal["fake", "gemini"] = "fake"
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str | None = None  # a current model id from Google AI Studio
    # The model for second opinions on what GEMINI_MODEL can't decide (docs/adr/0006); unset: GEMINI_MODEL.
    GEMINI_SECOND_OPINION_MODEL: str | None = None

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
            raise ValueError("MODERATION_PROVIDER=fake approves everything; set gemini in staging/prod")
        if self.MODERATION_PROVIDER == "gemini" and not (self.GEMINI_API_KEY and self.GEMINI_MODEL):
            raise ValueError("MODERATION_PROVIDER=gemini needs GEMINI_API_KEY and GEMINI_MODEL")

    @property
    def cors_origins(self) -> list[str]:
        """CORS_ORIGINS as a list of web origins (also the WebSocket origins allowed to open subscriptions)."""
        return [_web_origin(entry.strip()) for entry in self.CORS_ORIGINS.split(",") if entry.strip()]

    model_config = SettingsConfigDict(
        env_file=get_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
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
