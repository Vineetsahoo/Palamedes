"""Notifier service settings."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class NotifierSettings(BaseModel):
    jsm_base_url: str = Field(
        default_factory=lambda: os.environ.get("JSM_BASE_URL", "http://127.0.0.1:9099")
    )
    jsm_api_key: str = Field(default_factory=lambda: os.environ.get("JSM_API_KEY", ""))
    console_url: str = Field(
        default_factory=lambda: os.environ.get("CONSOLE_URL", "http://127.0.0.1:8080")
    )
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
        )
    )
    poll_interval_seconds: int = 30
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
