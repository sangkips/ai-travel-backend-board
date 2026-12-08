"""Startup settings: staging and prod refuse configurations that would be unsafe to run."""

import re

import pytest

from src.settings import Settings

# Everything staging/prod need apart from the signing key.
DEPLOYED = {
    "DATABASE_URL": "postgresql+asyncpg://travel:travel@db:5432/travel",
    "VALKEY_URL": "redis://valkey:6379/0",
    "MODERATION_PROVIDER": "gemini",
    "GEMINI_API_KEY": "key",
    "GEMINI_MODEL": "model",
    "STORAGE_ENDPOINT_URL": "https://r2.example.com",
    "STORAGE_ACCESS_KEY_ID": "id",
    "STORAGE_SECRET_ACCESS_KEY": "secret",
    "PHOTO_INCOMING_BUCKET": "incoming",
    "PHOTO_PUBLIC_BUCKET": "public",
    "PHOTO_PUBLIC_BASE_URL": "https://photos.example.com",
}
UNSAFE_KEY = "SECRET_KEY must be a random value of at least 32 bytes in staging and prod (openssl rand -hex 32)"


def test_prod_refuses_to_start_with_the_built_in_signing_key():
    with pytest.raises(ValueError, match=re.escape(UNSAFE_KEY)):
        Settings(ENVIRONMENT="prod", SECRET_KEY="change-me-in-production", **DEPLOYED)


def test_staging_refuses_to_start_with_a_signing_key_under_32_bytes():
    with pytest.raises(ValueError, match="SECRET_KEY must be a random value of at least 32 bytes"):
        Settings(ENVIRONMENT="staging", SECRET_KEY="x" * 31, **DEPLOYED)


def test_prod_starts_with_a_strong_signing_key():
    # Regression guard (mutation-verified): the check doesn't refuse good keys.
    settings = Settings(ENVIRONMENT="prod", SECRET_KEY="0f" * 32, **DEPLOYED)

    assert settings.ENVIRONMENT == "prod"


def test_dev_still_starts_with_the_built_in_signing_key():
    # Regression guard (mutation-verified): only staging and prod are strict.
    settings = Settings(ENVIRONMENT="dev", SECRET_KEY="change-me-in-production", **DEPLOYED)

    assert settings.ENVIRONMENT == "dev"


def test_prod_refuses_to_start_with_the_placeholder_key_from_env_example():
    from pathlib import Path

    example = Path(__file__).parent.parent / ".env.example"
    placeholder = next(
        line.split("=", 1)[1].split("#")[0].strip()
        for line in example.read_text().splitlines()
        if line.startswith("SECRET_KEY=")
    )
    assert len(placeholder.encode()) >= 32  # long enough that only the placeholder rule can refuse it

    with pytest.raises(ValueError, match="SECRET_KEY must be a random value of at least 32 bytes"):
        Settings(ENVIRONMENT="prod", SECRET_KEY=placeholder, **DEPLOYED)


def test_a_web_origin_with_a_path_is_refused_with_a_clear_message():
    message = "CORS_ORIGINS lists web origins (scheme://host[:port], no path), comma-separated: not 'https://app.example.com/web'"
    with pytest.raises(ValueError, match=re.escape(message)):
        Settings(ENVIRONMENT="dev", CORS_ORIGINS="https://ok.example.com, https://app.example.com/web", **DEPLOYED)


def test_web_origins_are_listed_without_spaces_or_a_trailing_slash():
    settings = Settings(ENVIRONMENT="dev", CORS_ORIGINS=" https://app.example.com/ ,http://localhost:5173", **DEPLOYED)

    assert settings.cors_origins == ["https://app.example.com", "http://localhost:5173"]


def test_a_copy_of_env_example_starts():
    from pathlib import Path

    settings = Settings(_env_file=Path(__file__).parent.parent / ".env.example")  # type: ignore[call-arg]

    assert settings.MODERATION_PROVIDER == "fake"


def test_an_empty_base_url_means_openais_own(monkeypatch):
    # Regression guard (mutation-verified): "" would send every request to a relative URL.
    monkeypatch.setenv("MODERATION_PROVIDER", "openai")
    monkeypatch.setenv("MODERATION_MODEL", "gpt-test")
    monkeypatch.setenv("MODERATION_API_KEY", "sk-test")
    monkeypatch.setenv("MODERATION_BASE_URL", "")

    first, second = Settings(ENVIRONMENT="dev", **{**DEPLOYED, "MODERATION_PROVIDER": "openai"}).moderation_models

    assert first.base_url is None
    assert second.base_url is None


OPENAI = {**DEPLOYED, "MODERATION_PROVIDER": "openai", "MODERATION_MODEL": "gpt-test", "MODERATION_API_KEY": "sk-1"}


def test_a_second_opinion_from_another_server_needs_its_own_key_not_the_firsts():
    with pytest.raises(ValueError, match="MODERATION_SECOND_OPINION_API_KEY"):
        Settings(ENVIRONMENT="dev", **OPENAI, MODERATION_SECOND_OPINION_BASE_URL="https://api.groq.example/openai/v1")


def test_a_base_url_for_gemini_is_refused_rather_than_ignored():
    with pytest.raises(ValueError, match="MODERATION_BASE_URL is for openai"):
        Settings(ENVIRONMENT="dev", **DEPLOYED, MODERATION_BASE_URL="https://proxy.internal")
