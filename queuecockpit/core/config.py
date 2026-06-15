"""Application settings.

These are broker-neutral knobs read from the environment (prefix ``QUEUECOCKPIT_``) or a
``.env`` file. Arq-specific details (key prefixes, custom deserializer) live with the Arq
adapter so that the core stays decoupled from any single broker.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CockpitSettings(BaseSettings):
    """Runtime configuration for a queuecockpit deployment."""

    model_config = SettingsConfigDict(
        env_prefix="QUEUECOCKPIT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Backend connection
    redis_url: str = "redis://localhost:6379"
    # ``None`` lets the adapter fall back to its own default queue name.
    queue_name: str | None = None

    # History persistence
    history_enabled: bool = True
    history_db_path: str = "queuecockpit.sqlite"
    poll_interval_seconds: float = Field(default=5.0, gt=0)

    # Pagination guards
    default_page_size: int = Field(default=25, ge=1)
    max_page_size: int = Field(default=200, ge=1)

    # Throughput timeline
    throughput_window_hours: float = Field(default=24.0, gt=0)
    throughput_buckets: int = Field(default=48, ge=1)

    # Logging
    log_level: str = "INFO"
    json_logs: bool = True
