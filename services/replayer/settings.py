"""Replayer service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class ReplayerSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    raw_topic: str = "tx.raw"
    input_path: Path = Field(
        default_factory=lambda: Path(os.environ.get("PALAMEDES_DATA_PATH", "data/hi_small.parquet"))
    )
    speed: float = Field(default_factory=lambda: float(os.environ.get("REPLAY_SPEED", "60.0")))
    hours: float = Field(default_factory=lambda: float(os.environ.get("REPLAY_HOURS", "1.0")))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
