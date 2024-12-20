"""Sink service entrypoint (idempotent Postgres writer with Kafka commit after DB commit)."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import psycopg

from services.common import JsonLogger, ShutdownFlag
from services.common.bus import (
    BATCH_SIZE,
    POLL_MS,
    create_kafka_consumer,
    open_postgres_connection,
)
from services.sink.handler import insert_score, insert_transaction
from services.sink.settings import SinkSettings

INSERTS: dict[str, Callable[[Any, Mapping[str, object]], None]] = {
    "tx.valid": insert_transaction,
    "tx.scored": insert_score,
}
# Only a problem with the row itself may skip it. A lost connection or a missing table must stop
# the sink, so Kafka keeps the messages.
BAD_ROW = (
    psycopg.DataError,
    psycopg.IntegrityError,
    KeyError,
    TypeError,
    ValueError,
    OverflowError,
)


def store_batch(
    conn: Any, rows: Sequence[tuple[str, Mapping[str, object]]], logger: JsonLogger
) -> None:
    """Save a batch in one commit; if one row is bad, save the others and log the bad one."""
    try:
        for topic, payload in rows:
            INSERTS[topic](conn, payload)
        conn.commit()
        return
    except BAD_ROW:
        conn.rollback()
    for topic, payload in rows:
        try:
            INSERTS[topic](conn, payload)
            conn.commit()
        except BAD_ROW as exc:
            conn.rollback()
            logger.log(
                "ERROR",
                "row_skipped",
                "Row cannot be stored",
                topic=topic,
                event_id=payload.get("event_id"),
                error=type(exc).__name__,
            )


def run() -> None:
    settings = SinkSettings()
    logger = JsonLogger("sink", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    logger.log("INFO", "sink_started", "Idempotent Postgres sink initialized")

    if os.environ.get("PALAMEDES_LIVE") == "1":
        conn = open_postgres_connection(settings.database_url)
        consumer = create_kafka_consumer(
            [settings.valid_topic, settings.scored_topic],
            settings.kafka_bootstrap,
            group_id="palamedes-sink",
        )
        try:
            while not shutdown.stop_requested:
                batches = consumer.poll(timeout_ms=POLL_MS, max_records=BATCH_SIZE)
                rows = [
                    (msg.topic, msg.value if isinstance(msg.value, dict) else {})
                    for batch in batches.values()
                    for msg in batch
                ]
                if rows:
                    store_batch(conn, rows, logger)
                    consumer.commit()
        finally:
            consumer.close()
            conn.close()
            logger.log("INFO", "sink_stopped", "Sink shut down cleanly")


if __name__ == "__main__":
    run()
