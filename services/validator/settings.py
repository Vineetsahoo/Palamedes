"""Validator service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class ValidatorSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    raw_topic: str = "tx.raw"
    valid_topic: str = "tx.valid"
    dlq_topic: str = "tx.dlq"
    adapter_path: Path = Field(default_factory=lambda: Path("adapters/payments.yml"))
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
