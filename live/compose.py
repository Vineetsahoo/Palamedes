"""The real containers, with real Kafka and PostgreSQL, started by Docker Compose.

    python -m live.run --on compose --seed 1

It removes the containers AND their stored data before and after each situation.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
SERVICES = ("validator", "scorer", "sink", "classifier", "fixbot", "repairer")
PROJECT = "palamedes-live"  # never the project of a normal start, so its data stays safe
DSN = "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"


class ComposeSystem:
    """Offers the actions that live/scenario.py needs."""

    def __init__(self) -> None:
        self.folder = ROOT / ".live"
        self.folder.mkdir(exist_ok=True)
        self.people_dir = ROOT / "config/approvers"
        if any(self.people_dir.glob("*.json")):
            raise SystemExit(
                "config/approvers has real people in it. Use a clean copy of the repo."
            )
        self.producer: Any = None
        self._compose("down", "--volumes", "--remove-orphans")

    def _compose(self, *args: str) -> str:
        command = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml"]
        command += ["-f", "live/compose.yml", "--profile", "core", *args]
        env = {**os.environ, "PALAMEDES_COMMIT": "live-test"}
        done = subprocess.run(
            command, check=False, cwd=ROOT, env=env, capture_output=True, text=True
        )
        if done.returncode:
            raise RuntimeError(f"docker compose {args[0]} failed: {done.stderr[-3000:]}")
        return done.stdout

    def _write_settings(self, settings: dict[str, Any]) -> None:
        text = yaml.safe_dump(settings, sort_keys=False)
        (self.folder / "scoring.yml").write_text(text, encoding="utf-8")

    def start(self, settings: dict[str, Any]) -> None:
        from kafka import KafkaProducer

        self._write_settings(settings)
        self._compose("up", "--detach", "--wait", "kafka", "postgres")
        self._compose("up", "--detach", "--no-build", *SERVICES)
        self.producer = KafkaProducer(
            bootstrap_servers="127.0.0.1:9092",
            acks="all",
            retries=10,  # the first message makes the topic, and Kafka may not be ready for it
            value_serializer=lambda v: json.dumps(v).encode(),
        )

    def release(self, settings: dict[str, Any]) -> None:
        self._write_settings(settings)
        self._compose("up", "--detach", "--no-build", "--no-deps", "--force-recreate", "scorer")

    @property
    def seal_public(self) -> Path:
        path = self.folder / "seal.pub.json"
        self._compose("cp", "repairer:/app/seal-public/seal.pub.json", str(path))
        return path

    def send(self, payments: list[dict[str, object]]) -> None:
        sent = [self.producer.send("tx.raw", value=payment) for payment in payments]
        for message in sent:  # a lost payment must stop the test, not change its result
            message.get(timeout=30)

    def rows(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
        with psycopg.connect(DSN) as conn:
            return list(conn.execute(sql, params or None).fetchall())

    def write(self, sql: str, params: tuple[object, ...] = ()) -> None:
        with psycopg.connect(DSN) as conn:
            conn.execute(sql, params or None)

    def logs(self) -> str:
        return self._compose("logs", "--no-color", "--tail", "40", *SERVICES)

    def stop(self) -> None:
        if self.producer:
            self.producer.close()
        for path in self.people_dir.glob("person-*.json"):  # made by this test
            path.unlink()
        self._compose("down", "--volumes", "--remove-orphans")
