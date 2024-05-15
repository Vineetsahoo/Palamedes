"""Scorer service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class ScorerSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    valid_topic: str = "tx.valid"
    scored_topic: str = "tx.scored"
    model_dir: Path = Field(default_factory=lambda: Path("models"))
    scoring_config_path: Path = Field(default_factory=lambda: Path("config/scoring.yml"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
