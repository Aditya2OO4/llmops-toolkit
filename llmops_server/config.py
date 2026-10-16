"""Server configuration. Env vars only (LLMOPS_*)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class ServerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LLMOPS_", extra="ignore")

    db_url: str = "sqlite:///./llmops-dev.db"  # SQLite is a dev-only fallback
    loki_url: str = ""  # empty disables the Loki push
    api_key: str = ""  # empty means every ingest request is rejected (401)
    writer_queue_max: int = 50_000
    loki_queue_max: int = 20_000
