"""Local-only application settings loaded from the ignored environment file."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import Field, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_enabled: bool = False
    openrouter_low_risk_model: str = "deepseek/deepseek-v4-flash"
    openrouter_strong_model: str = "qwen/qwen3.7-max"
    jwt_secret: str = Field(
        default="replace-this-local-secret-with-at-least-32-characters",
        validation_alias="SHOPPILOT_JWT_SECRET",
    )
    cors_origins: str = Field(
        default="http://localhost:3000", validation_alias="SHOPPILOT_CORS_ORIGINS"
    )
    database_url: str = Field(
        default="postgresql://shoppilot:shoppilot@localhost:5432/shoppilot",
        validation_alias="SHOPPILOT_DATABASE_URL",
    )
    audit_database_url: str = Field(
        default="sqlite:///./data/shoppilot-audit.db",
        validation_alias="SHOPPILOT_AUDIT_DATABASE_URL",
    )
    commerce_database_url: str = Field(
        default="", validation_alias="SHOPPILOT_COMMERCE_DATABASE_URL"
    )
    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="SHOPPILOT_REDIS_URL")
    redis_enabled: bool = Field(default=False, validation_alias="SHOPPILOT_REDIS_ENABLED")
    pgvector_enabled: bool = Field(default=False, validation_alias="SHOPPILOT_PGVECTOR_ENABLED")
    retention_days: Annotated[PositiveInt, Field(le=365)] = Field(
        default=30, validation_alias="SHOPPILOT_RETENTION_DAYS"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
