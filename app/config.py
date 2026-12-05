"""Runtime configuration. Every endpoint and secret comes from the environment."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MINI_", extra="ignore", case_sensitive=False)

    database_url: str = "sqlite+pysqlite:///./mini_posts.db"
    image_signing_secret: str = Field(default="insecure-development-secret", min_length=16)
    image_url_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    media_public_base_url: str = ""
    thumb_max_width: int = Field(default=480, ge=16)
    large_max_width: int = Field(default=1600, ge=16)
    iam_stub_tokens: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
