"""Classifier service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class ClassifierSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
        )
    )
    valid_topic: str = "tx.valid"
    dlq_topic: str = "tx.dlq"
    scored_topic: str = "tx.scored"
    drift_topic: str = "ops.drift"
    incidents_topic: str = "ops.incidents"
    console_url: str = Field(
        default_factory=lambda: os.environ.get("CONSOLE_URL", "http://127.0.0.1:8080")
    )
    es_url: str = Field(default_factory=lambda: os.environ.get("ELASTICSEARCH_URL", ""))
    window_events: int = Field(
        default_factory=lambda: int(os.environ.get("PALAMEDES_WINDOW_EVENTS", "250"))
    )
    decide_config_path: Path = Field(default_factory=lambda: Path("config/decide.yml"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
