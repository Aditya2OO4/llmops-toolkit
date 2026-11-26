"""SDK configuration. Env vars only (LLMOPS_*); no hardcoded keys."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_service(name: str) -> str:
    """`MyApp` -> `myapp`, `my app!` -> `my-app-`: the wire format only takes [a-z0-9._-]."""
    return re.sub(r"[^a-z0-9._-]", "-", name.strip().lower())[:64]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LLMOPS_", extra="ignore")

    service: str = Field(default="unknown-service", pattern=r"^[a-z0-9._-]{1,64}$")
    env: str = Field(default="local", min_length=1, max_length=32)
    url: str = "http://127.0.0.1:8765"  # not localhost: ::1 first on Windows
    api_key: str = ""
    capture_content: bool = False
    online_eval_sample: float = Field(default=0.0, ge=0.0, le=1.0)  # share of LLM calls scored
    online_eval_evaluators: str = "relevance"  # comma-separated registry names
    online_eval_queue_max: int = Field(default=100, ge=1)  # pending samples; extra are dropped
    capture_logs: bool = True  # forward stdlib log records at/above log_level
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_ignore_loggers: str = ""  # comma-separated logger names (prefixes) that are not forwarded
    redact_patterns: list[str] = Field(
        default_factory=list
    )  # JSON list of regexes; matches -> [redacted]
    pricing_file: str = ""  # JSON price table merged over the built-in one
    auto_instrument: bool = True  # patch httpx / SQLAlchemy when installed
    queue_poll_interval: float = Field(default=8.0, gt=0)  # seconds; 8+1 flush+5 scrape <= 15 (FR3)
    queue_max: int = Field(default=10_000, ge=1)  # event buffer cap; oldest dropped when full
    queue_max_bytes: int = Field(
        default=32 * 1024 * 1024, ge=0
    )  # approx. bytes buffered; oldest dropped when full (0 = count limit only)
    redact_builtin: bool = True  # mask emails, API keys and card numbers in captured content
    propagate_hosts: str = ""  # comma-separated host[:port] that get the trace header (httpx)
    guard_client_id: bool = True  # add client.id / client.ua_family (hashed) to request spans
    accept_trace_header: bool = True  # continue a trace named in an incoming x-llmops-trace header
    echo_trace_header: bool = True  # put x-llmops-trace on every response (trace id for support)
    code_location: Literal["relative", "off"] = (
        "relative"  # file/function/line of each step ("off" = none)
    )
    guard_salt: str = ""  # same value in every worker and on the server: stable, shared visitor ids

    @field_validator("service", mode="before")
    @classmethod
    def _normalize_service(cls, v: object) -> object:
        return normalize_service(v) if isinstance(v, str) else v
