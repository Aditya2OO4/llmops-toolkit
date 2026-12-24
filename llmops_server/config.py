"""Server configuration. Env vars only (LLMOPS_*)."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LLMOPS_", extra="ignore")

    db_url: str = "sqlite:///./llmops-dev.db"  # SQLite is a dev-only fallback
    loki_url: str = ""  # empty disables the Loki push
    # Optional advanced tools, only for health and links on the Advanced page (empty = not used)
    prometheus_url: str = ""
    grafana_url: str = ""  # where the server checks Grafana's health
    grafana_public_url: str = ""  # where a browser opens Grafana (defaults to grafana_url)
    api_key: str = ""  # empty means every ingest request is rejected (401)
    allow_remote_ui: bool = False  # screens for any caller with NO sign-in (D4)
    ui_password_hash: str = ""  # from `llmops password`; set = everyone signs in (ui_auth)
    ui_session_hours: float = Field(default=168, gt=0)  # how long a sign-in lasts
    allowed_hosts: str = (
        ""  # extra host names the screens answer to (comma-separated); see web_guard
    )
    beacon_key: str = ""  # public key for guard.js: random, 16+ chars, not the API key (F-010)
    beacon_max_per_prefix: int = Field(default=60, ge=1)  # events per IP prefix per minute
    beacon_max_per_minute: int = Field(default=3000, ge=1)  # all beacon events per minute
    beacon_max_per_day: int = Field(default=200_000, ge=1)  # stored beacon rows per service per day
    beacon_allowed_origins: str = ""  # comma-separated page origins; empty = any (F-003)
    writer_queue_max: int = 50_000
    writer_queue_max_bytes: int = Field(default=128 * 1024 * 1024, ge=0)  # about; 0 = count only
    loki_queue_max: int = 20_000
    loki_queue_max_bytes: int = Field(default=64 * 1024 * 1024, ge=0)  # about; 0 = count only
    retention_spans_days: float = Field(default=7, gt=0)  # spans older than this are deleted
    retention_days: float = Field(default=90, gt=0)  # llm_calls, tasks, eval rows
    retention_interval_s: float = Field(default=86_400, ge=0)  # 0 disables the in-server job
    retention_logs_days: float = Field(default=7, gt=0)  # Postgres logs copy (product UI)
    retention_rollups_days: float = Field(default=90, gt=0)  # UI rollup tables
    retention_map_days: float = Field(default=15, gt=0)  # App map step rollups and arrows
    guard_retention_days: float = Field(default=8, gt=0)  # per-visitor request counts (Guard)
    guard_config: str = ""  # optional guard.yaml that overrides the packaged thresholds
    guard_salt: str = (
        ""  # same value as the SDK's LLMOPS_GUARD_SALT so beacon and request ids match
    )
    guard_browser_rules: bool = (
        False  # turn on GUARD-006..008 (off until G2 measures false positives)
    )
    ui_dir: str = ""  # built UI (index.html + assets); empty = llmops_server/static
    # App map "All code" (docs/APP_MAP.md Part 2): a folder of Python code this server may read with
    # `ast` (never imported or run). Empty = off. Names, first docstring lines and file:line only.
    code_map_root: str = ""
    code_map_include_tests: bool = False  # also read tests/ and test_*.py
    code_map_max_files: int = Field(default=5000, ge=1)
    code_map_max_file_kb: int = Field(default=1024, ge=1)  # larger files are skipped
    code_map_time_budget_s: float = Field(default=10, gt=0)  # then a partial map (truncated)
    insights_interval_s: float = Field(default=60, ge=0)  # evaluator period; 0 disables it
    insights_resolve_after_s: float = Field(default=0, ge=0)  # 0 = insights.yaml (10 minutes)
    insights_config: str = ""  # optional insights.yaml that overrides the packaged thresholds
    # Guard notifications (G3). Secrets live here, never in the database or the API.
    public_url: str = ""  # where people open this UI; used for the link inside messages
    notify_interval_s: float = Field(default=60, ge=0)  # 0 disables sending
    notify_allow_private: bool = False  # allow webhooks to private/loopback addresses
    notify_max_attempts: int = Field(default=3, ge=1)
    smtp_host: str = ""  # empty = email is not available
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
