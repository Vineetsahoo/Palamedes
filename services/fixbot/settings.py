"""Fix bot service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class FixbotSettings(BaseModel):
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
