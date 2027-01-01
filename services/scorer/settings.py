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
    control_topic: str = "ops.control"
    releases_topic: str = "ops.releases"
    approvers_dir: Path = Field(
        default_factory=lambda: Path(os.environ.get("PALAMEDES_APPROVERS_DIR", "config/approvers"))
    )
    commit_sha: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_COMMIT", "unknown"))
    model_dir: Path = Field(default_factory=lambda: Path("models"))
    scoring_config_path: Path = Field(default_factory=lambda: Path("config/scoring.yml"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
