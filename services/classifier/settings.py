"""Classifier service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class ClassifierSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    incidents_topic: str = "ops.incidents"
    decide_config_path: Path = Field(default_factory=lambda: Path("config/decide.yml"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
