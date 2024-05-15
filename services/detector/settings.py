"""Detector service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class DetectorSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    scored_topic: str = "tx.scored"
    detector_config_path: Path = Field(default_factory=lambda: Path("config/detector.yml"))
    state_path: Path = Field(default_factory=lambda: Path("data/detector_state.json"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
