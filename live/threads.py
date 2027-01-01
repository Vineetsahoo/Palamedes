"""The services as threads in one process, with a real PostgreSQL and a replaced Kafka.

Fast enough for the tests. It does not prove anything about Kafka or the containers; live/compose.py
does that.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
SERVICES = ("validator", "scorer", "sink", "classifier", "fixbot", "repairer")


def postgres_binaries() -> Path | None:
    """The newest PostgreSQL server programs on this computer, if there are any."""
    found = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    return found[-1].parent if found else None


class Postgres:
    """A throwaway PostgreSQL that only this process can reach."""

    def __init__(self, folder: Path) -> None:
        programs = postgres_binaries()
        assert programs is not None
        self.programs, self.data, self.folder = programs, folder / "data", folder
        # PostgreSQL refuses to run as root, so hand it to another user when we are root.
        self.prefix = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
        if self.prefix:
            shutil.chown(folder, "postgres")
            folder.chmod(0o755)
        self._run("initdb", "-D", str(self.data), "-U", "palamedes", "-A", "trust", "-N")
        options = f"-k {folder} -c listen_addresses='' -c fsync=off"
        self._run(
            "pg_ctl", "-D", str(self.data), "-o", options, "-w", "-l", f"{folder}/log", "start"
        )
        self.url = f"host={folder} user=palamedes dbname=palamedes"
        with psycopg.connect(f"host={folder} user=palamedes dbname=postgres", autocommit=True) as c:
            c.execute("CREATE DATABASE palamedes")
        with psycopg.connect(self.url) as conn:
            for file in sorted((ROOT / "warehouse/migrations").glob("*.sql")):
                conn.execute(file.read_text(encoding="utf-8"))

    def _run(self, program: str, *args: str) -> None:
        subprocess.run(
            [*self.prefix, str(self.programs / program), *args],
            check=True,
            stdout=subprocess.DEVNULL,
            cwd=self.folder,
        )

    def stop(self) -> None:
        self._run("pg_ctl", "-D", str(self.data), "-m", "immediate", "stop")


class Broker:
    """Topics as lists. Every group remembers how far it has read."""

    def __init__(self) -> None:
        self.topics: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.offsets: dict[tuple[str, str], int] = defaultdict(int)
        self.changed = threading.Condition()

    def send(self, topic: str, value: dict[str, Any]) -> None:
        with self.changed:
            self.topics[topic].append(json.loads(json.dumps(value)))
            self.changed.notify_all()

    def producer(self, _servers: str) -> Any:
        done = SimpleNamespace(get=lambda timeout=0: None)

        def _send(topic: str, key: str = "", value: Any = None, headers: Any = None) -> Any:
            self.send(topic, value)
            return done

        return SimpleNamespace(send=_send, flush=lambda: None, close=lambda: None)

    def consumer(self, topics: list[str], _servers: str, group_id: str) -> _Consumer:
        return _Consumer(self, topics, group_id)


class _Consumer:
    def __init__(self, broker: Broker, topics: list[str], group: str) -> None:
        self.broker, self.topics, self.group = broker, topics, group
        self.at = {t: broker.offsets[group, t] for t in topics}

    def _take(self, limit: int) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {}
        for topic in self.topics:
            start = self.at[topic]
            values = self.broker.topics[topic][start : start + limit]
            if values:
                out[topic] = [
                    SimpleNamespace(
                        topic=topic, partition=0, offset=start + i, timestamp=0, value=v, headers=[]
                    )
                    for i, v in enumerate(values)
                ]
                self.at[topic] += len(values)
        return out

    def poll(self, timeout_ms: int = 1000, max_records: int = 500) -> dict[str, list[Any]]:
        with self.broker.changed:
            out = self._take(max_records)
            if not out:
                self.broker.changed.wait(timeout_ms / 1000)
                out = self._take(max_records)
            return out

    def __iter__(self) -> Iterator[Any]:
        while True:
            # Small steps, so that topics mix as they do with a real broker.
            batches = self.poll(1000, 20)
            if not batches:
                return
            for batch in batches.values():
                yield from batch

    def commit(self) -> None:
        for topic, at in self.at.items():
            self.broker.offsets[self.group, topic] = at

    def close(self) -> None:
        return None


class _EveryMessage:
    def __init__(self, broker: Broker, topic: str) -> None:
        self.broker, self.topic, self.at = broker, topic, 0

    def read(self) -> list[dict[str, Any]]:
        new = self.broker.topics[self.topic][self.at :]
        self.at += len(new)
        return new

    def close(self) -> None:
        return None


class ThreadSystem:
    """Offers the actions that live/scenario.py needs."""

    def __init__(self, model_dir: Path, window_events: int = 250) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="palamedes-live-"))
        self.home = os.getcwd()
        for name in ("config", "adapters"):
            shutil.copytree(ROOT / name, self.folder / name)
        (self.folder / "models").symlink_to(model_dir.resolve())
        self.people_dir = self.folder / "config/approvers"
        self.seal_public = self.folder / "seal.pub.json"
        # Its own folder, because another user has to be able to enter it.
        self.database = Path(tempfile.mkdtemp(prefix="palamedes-pg-"))
        self.postgres = Postgres(self.database)
        self.broker = Broker()
        self.flags: dict[str, Any] = {}
        self.threads: dict[str, threading.Thread] = {}
        self.errors: list[str] = []
        role = "options='-c role=palamedes_app'"
        self.patches = [
            patch.dict(
                os.environ,
                {
                    "PALAMEDES_LIVE": "1",
                    "DATABASE_URL": f"{self.postgres.url} {role}",
                    "PALAMEDES_WINDOW_EVENTS": str(window_events),
                    "PALAMEDES_SEAL_KEY": str(self.folder / "seal.key"),
                    "PALAMEDES_SEAL_PUBLIC": str(self.seal_public),
                    "PALAMEDES_LOG_DIR": str(self.folder / "logs"),
                    "ELASTICSEARCH_URL": "",
                    "FIXBOT_APP_KEY": "",
                },
            )
        ]
        bus = importlib.import_module("services.common.bus")
        for name in SERVICES:
            module = importlib.import_module(f"services.{name}.main")
            for attribute, value in (
                ("ShutdownFlag", lambda name=name: self.flags[name]),
                ("create_kafka_consumer", self.broker.consumer),
                ("create_kafka_producer", self.broker.producer),
                ("EveryMessageReader", lambda topic, _servers: _EveryMessage(self.broker, topic)),
            ):
                if hasattr(module, attribute):
                    self.patches.append(patch.object(module, attribute, value))
        # run_kafka_worker makes its own flag, so give each thread the flag of its service.
        self.patches += [
            patch.object(bus, "ShutdownFlag", lambda: self.flags[threading.current_thread().name]),
            patch.object(bus, "create_kafka_consumer", self.broker.consumer),
            patch.object(bus, "create_kafka_producer", self.broker.producer),
        ]
        for item in self.patches:
            item.start()
        os.chdir(self.folder)

    def _start(self, name: str) -> None:
        self.flags[name] = SimpleNamespace(stop_requested=False, install=lambda: None)
        module = importlib.import_module(f"services.{name}.main")

        def _run() -> None:
            try:
                module.run()
            except Exception as exc:  # a thread must report its failure, not hide it
                self.errors.append(f"{name}: {exc!r}")
                raise

        self.threads[name] = threading.Thread(target=_run, name=name, daemon=True)
        self.threads[name].start()

    def _write_settings(self, settings: dict[str, Any]) -> None:
        path = self.folder / "config/scoring.yml"
        path.write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8")

    def start(self, settings: dict[str, Any]) -> None:
        self._write_settings(settings)
        for name in SERVICES:
            self._start(name)
        time.sleep(1)

    def release(self, settings: dict[str, Any]) -> None:
        self._write_settings(settings)
        self.restart("scorer")

    def restart(self, name: str) -> None:
        self.flags[name].stop_requested = True
        self.threads[name].join(30)
        self._start(name)

    def send(self, payments: list[dict[str, object]]) -> None:
        if self.errors:
            raise RuntimeError("; ".join(self.errors))
        for payment in payments:
            self.broker.send("tx.raw", payment)

    def rows(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.postgres.url) as conn:
            return list(conn.execute(sql, params or None).fetchall())

    def write(self, sql: str, params: tuple[object, ...] = ()) -> None:
        with psycopg.connect(self.postgres.url) as conn:
            conn.execute(sql, params or None)

    def stop(self) -> None:
        for flag in self.flags.values():
            flag.stop_requested = True
        for thread in self.threads.values():
            thread.join(30)
        os.chdir(self.home)
        for item in reversed(self.patches):
            item.stop()
        self.postgres.stop()
        for folder in (self.folder, self.database):
            shutil.rmtree(folder, ignore_errors=True)
