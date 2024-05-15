"""Sink service settings."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class SinkSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
        )
    )
    valid_topic: str = "tx.valid"
    scored_topic: str = "tx.scored"
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
