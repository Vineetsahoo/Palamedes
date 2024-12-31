"""Fix bot service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FixbotSettings(BaseModel):
    model_config = ConfigDict(validate_default=True, hide_input_in_errors=True)

    repo_root: Path = Field(default_factory=lambda: Path("."))
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
        )
    )
    incidents_topic: str = "ops.incidents"
    github_repo: str = Field(
        default_factory=lambda: os.environ.get("GITHUB_REPOSITORY", "owner/palamedes")
    )
    fixbot_app_key: str = Field(default_factory=lambda: os.environ.get("FIXBOT_APP_KEY", ""))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))

    @field_validator("fixbot_app_key")
    @classmethod
    def refuse_private_key(cls, value: str) -> str:
        """The key is sent to GitHub as a bearer token, so a private key must never get here."""
        if "PRIVATE KEY" in value:
            raise ValueError("FIXBOT_APP_KEY must be an installation token, not the private key")
        return value
