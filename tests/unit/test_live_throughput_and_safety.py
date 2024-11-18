"""Live worker tests: no silent message loss, batching, bounded memory, bad rows, file logs."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

import services.common.bus as bus
from palamedes.schema import AdapterConfig
from services.common import JsonLogger
from services.sink.main import store_batch
from services.validator.handler import ValidatorProcessor


class _Consumer:
    def __init__(self, count: int, flag: Any) -> None:
        self.messages = [SimpleNamespace(value={"n": i}, headers=[]) for i in range(count)]
        self.flag = flag
        self.commits = 0

    def poll(self, timeout_ms: int, max_records: int) -> dict[str, list[Any]]:
        assert timeout_ms > 0
        batch, self.messages = self.messages[:max_records], self.messages[max_records:]
        if not self.messages:
            self.flag.stop_requested = True
        return {"partition-0": batch} if batch else {}

    def commit(self) -> None:
        self.commits += 1

    def close(self) -> None:
        return None


class _Producer:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.sent = 0
        self.flushes = 0

    def send(self, _topic: str, **_kwargs: Any) -> Any:
        self.sent += 1

        def _get(timeout: float) -> None:
            assert timeout > 0
            if self.error is not None:
                raise self.error

        return SimpleNamespace(get=_get)

    def flush(self) -> None:
        self.flushes += 1

    def close(self) -> None:
        return None


def _run_worker(
    monkeypatch: pytest.MonkeyPatch, producer: _Producer, count: int = 1000
) -> _Consumer:
    flag = SimpleNamespace(stop_requested=False, install=lambda: None)
    consumer = _Consumer(count, flag)
    monkeypatch.setattr(bus, "ShutdownFlag", lambda: flag)
    monkeypatch.setattr(bus, "create_kafka_consumer", lambda *_a: consumer)
    monkeypatch.setattr(bus, "create_kafka_producer", lambda _bs: producer)
    try:
        bus.run_kafka_worker(
            "test", ["in"], "group", lambda payload, _h: [("out", "k", payload)], "kafka:1"
        )
    finally:
        producer.consumer = consumer  # type: ignore[attr-defined]
    return consumer


def test_worker_handles_messages_in_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    producer = _Producer()
    consumer = _run_worker(monkeypatch, producer)
    assert producer.sent == 1000
    assert producer.flushes == consumer.commits <= 4


def test_worker_never_commits_when_a_send_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    producer = _Producer(error=RuntimeError("broker rejected the message"))
    with pytest.raises(RuntimeError):
        _run_worker(monkeypatch, producer)
    assert producer.consumer.commits == 0  # type: ignore[attr-defined]


class _SinkConn:
    def __init__(self) -> None:
        self.pending: list[str] = []
        self.saved: list[str] = []
        self.commits = 0

    def execute(self, _sql: str, params: tuple[object, ...]) -> None:
        if params[0] == "bad":
            raise psycopg.DataError("invalid input syntax for type uuid")
        self.pending.append(str(params[0]))

    def commit(self) -> None:
        self.commits += 1
        self.saved += self.pending
        self.pending = []

    def rollback(self) -> None:
        self.pending = []


def _score(event_id: str) -> dict[str, object]:
    return {
        "event_id": event_id,
        "event_time": "2026-01-01T00:00:00Z",
        "score": 0.5,
        "is_alert": False,
        "model_version": "m",
    }


def test_sink_saves_a_batch_in_one_commit() -> None:
    conn = _SinkConn()
    store_batch(conn, [("tx.scored", _score(str(i))) for i in range(50)], JsonLogger("sink"))
    assert (len(conn.saved), conn.commits) == (50, 1)


def test_sink_skips_only_the_bad_row() -> None:
    conn = _SinkConn()
    rows = [("tx.scored", _score("a")), ("tx.scored", _score("bad")), ("tx.scored", {})]
    store_batch(conn, [*rows, ("tx.scored", _score("b"))], JsonLogger("sink"))
    assert conn.saved == ["a", "b"]


def test_validator_remembers_a_limited_number_of_ids() -> None:
    proc = ValidatorProcessor(AdapterConfig(content_dedup_enabled=True), max_remembered=100)

    def _event(i: int) -> dict[str, object]:
        return {
            "event_id": f"00000000-0000-4000-8000-{i:012d}",
            "schema_version": 1,
            "event_time": "2022-09-06T10:14:00Z",
            "from_bank": "070",
            "from_account": f"A{i}",
            "to_bank": "1124",
            "to_account": "B",
            "amount_paid": "5.00",
            "pay_currency": "Euro",
            "amount_received": "5.00",
            "receiving_currency": "Euro",
            "pay_format": "Wire",
        }

    for i in range(250):
        assert proc.process_one(_event(i))[0] == "tx.valid"
    assert len(proc._seen_ids) == len(proc._seen_contents) == 100
    assert proc.process_one(_event(249))[1]["reason"] == "duplicate_event"


def test_logger_also_writes_the_file_that_filebeat_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PALAMEDES_LOG_DIR", str(tmp_path / "logs"))
    logger = JsonLogger("validator", run_id="r-file")
    logger.log("INFO", "started", "hello", is_laundering=1)
    logger.close()
    (line,) = (tmp_path / "logs" / "validator.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(line)
    assert record["message"] == "hello"
    assert "is_laundering" not in record


def test_logger_keeps_working_when_the_log_folder_is_not_writable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("PALAMEDES_LOG_DIR", str(blocker / "logs"))
    assert JsonLogger("validator").log("INFO", "started", "hello")["message"] == "hello"
