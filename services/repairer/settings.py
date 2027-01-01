"""Repair service settings."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class RepairerSettings(BaseModel):
    kafka_bootstrap: str = Field(
        default_factory=lambda: os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    )
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
        )
    )
    releases_topic: str = "ops.releases"
    control_topic: str = "ops.control"
    approvers_dir: Path = Field(
        default_factory=lambda: Path(os.environ.get("PALAMEDES_APPROVERS_DIR", "config/approvers"))
    )
    seal_key_path: Path = Field(
        default_factory=lambda: Path(os.environ.get("PALAMEDES_SEAL_KEY", ".keys/seal.key"))
    )
    seal_public_path: Path = Field(
        default_factory=lambda: Path(os.environ.get("PALAMEDES_SEAL_PUBLIC", ".keys/seal.pub.json"))
    )
    run_id: str = Field(default_factory=lambda: os.environ.get("PALAMEDES_RUN_ID", "r-local-01"))
