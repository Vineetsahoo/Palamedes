"""Kafka and PostgreSQL client helpers for live container execution (never imported by palamedes/)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from typing import Any

from services.common.logging import JsonLogger, ShutdownFlag, build_trace_headers

BATCH_SIZE = 500
POLL_MS = 1000
SEND_TIMEOUT_SECONDS = 30.0
MAX_QUOTED_CHARS = 10_000


def decode_json_message(raw: bytes) -> dict[str, Any]:
    """Decode a message; malformed input is wrapped so it reaches the DLQ, not a crash loop."""
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except ValueError, RecursionError:
        decoded = None
    if isinstance(decoded, dict):
        return decoded
    return {"unparseable_message": raw.decode("utf-8", errors="replace")[:MAX_QUOTED_CHARS]}


def create_kafka_producer(bootstrap_servers: str) -> Any:
    """Create a JSON KafkaProducer with explicit acks='all'."""
    from kafka import KafkaProducer  # type: ignore[import-untyped]

    return KafkaProducer(
        bootstrap_servers=bootstrap_servers,
        acks="all",
        key_serializer=lambda k: k.encode("utf-8") if isinstance(k, str) else k,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
    )


def create_kafka_consumer(
    topics: list[str],
    bootstrap_servers: str,
    group_id: str,
    auto_offset_reset: str = "earliest",
) -> Any:
    """Create a manual-commit KafkaConsumer so offsets commit only after processing/DB commit."""
    from kafka import KafkaConsumer  # type: ignore[import-untyped]

    return KafkaConsumer(
        *topics,
        bootstrap_servers=bootstrap_servers,
        group_id=group_id,
        enable_auto_commit=False,
        auto_offset_reset=auto_offset_reset,
        value_deserializer=decode_json_message,
        consumer_timeout_ms=1000,
    )


class EveryMessageReader:
    """Reads one topic from its beginning, without a group, so every copy of a service sees it all.

    Used for orders such as a rollback, which must still count after a restart.
    """

    def __init__(self, topic: str, bootstrap_servers: str) -> None:
        from kafka import KafkaConsumer, TopicPartition  # type: ignore[import-untyped]

        self._topic = topic
        self._partition = TopicPartition
        self._assigned = False
        self._consumer = KafkaConsumer(
            bootstrap_servers=bootstrap_servers,
            group_id=None,
            enable_auto_commit=False,
            value_deserializer=decode_json_message,
            metadata_max_age_ms=5000,
        )

    def _assign(self) -> bool:
        parts = self._consumer.partitions_for_topic(self._topic)
        if not parts:
            return False  # nobody has sent an order yet
        where = [self._partition(self._topic, p) for p in sorted(parts)]
        self._consumer.assign(where)
        self._consumer.seek_to_beginning(*where)
        self._assigned = True
        return True

    def read(self) -> list[dict[str, Any]]:
        """Every message that is there now and was not read before."""
        if not self._assigned and not self._assign():
            return []
        where = list(self._consumer.assignment())
        ends = self._consumer.end_offsets(where)
        out: list[dict[str, Any]] = []
        give_up_at = time.monotonic() + SEND_TIMEOUT_SECONDS
        while any(self._consumer.position(p) < ends[p] for p in where):
            if time.monotonic() > give_up_at:  # a missed order is worse than a restart
                raise TimeoutError(f"Kafka did not hand over all of {self._topic}")
            for batch in self._consumer.poll(timeout_ms=POLL_MS).values():
                out.extend(msg.value for msg in batch)
        return out

    def close(self) -> None:
        self._consumer.close()


def run_kafka_worker(
    service_name: str,
    topics: list[str],
    group_id: str,
    handler_fn: Callable[[dict[str, Any], dict[str, str]], list[tuple[str, str, dict[str, Any]]]],
    bootstrap_servers: str | None = None,
    logger: JsonLogger | None = None,
    before_batch: Callable[[], list[tuple[str, str, dict[str, Any]]]] | None = None,
) -> None:
    """Consume batches until SIGTERM; commit offsets only after every record was delivered."""
    bs = bootstrap_servers or os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
    log = logger or JsonLogger(service_name)
    shutdown = ShutdownFlag()
    shutdown.install()

    consumer = create_kafka_consumer(topics, bs, group_id)
    producer = create_kafka_producer(bs)
    log.log("INFO", f"{service_name}_loop_started", "Listening on Kafka topics", topics=topics)

    try:
        while not shutdown.stop_requested:
            pending = [
                producer.send(
                    topic,
                    key=key,
                    value=value,
                    headers=kafka_headers_from_mapping(build_trace_headers()),
                )
                for topic, key, value in (before_batch() if before_batch else [])
            ]
            batches = consumer.poll(timeout_ms=POLL_MS, max_records=BATCH_SIZE)
            messages = [msg for batch in batches.values() for msg in batch]
            if not messages and not pending:
                continue
            for msg in messages:
                headers = {
                    str(k): (
                        v.decode("utf-8", errors="replace")
                        if isinstance(v, (bytes, bytearray))
                        else str(v)
                    )
                    for k, v in (msg.headers or [])
                }
                payload = msg.value if isinstance(msg.value, dict) else {}
                for out_topic, out_key, out_val in handler_fn(payload, headers):
                    trace_hdrs = build_trace_headers(trace_id=headers.get("x-trace-id"))
                    kafka_hdrs = kafka_headers_from_mapping(trace_hdrs)
                    pending.append(
                        producer.send(out_topic, key=out_key, value=out_val, headers=kafka_hdrs)
                    )
            producer.flush()
            for future in pending:
                # Raises when the broker refused the record, so the batch is read again.
                future.get(timeout=SEND_TIMEOUT_SECONDS)
            if messages:
                consumer.commit()
    finally:
        producer.close()
        consumer.close()
        log.log("INFO", f"{service_name}_stopped", "Service shut down cleanly")


def open_postgres_connection(database_url: str | None = None) -> Any:
    """Open a PostgreSQL connection via psycopg with autocommit disabled."""
    import psycopg

    dsn = database_url or os.environ.get(
        "DATABASE_URL", "postgresql://palamedes:palamedes_local_dev@127.0.0.1:5432/palamedes"
    )
    return psycopg.connect(dsn, autocommit=False)


def kafka_headers_from_mapping(headers: Mapping[str, str]) -> list[tuple[str, bytes]]:
    return [(k, v.encode("utf-8")) for k, v in headers.items()]
