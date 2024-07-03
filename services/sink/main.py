"""Sink service entrypoint (idempotent Postgres writer with Kafka commit after DB commit)."""

from __future__ import annotations

import os
from typing import Any

from services.common import JsonLogger, ShutdownFlag
from services.common.bus import create_kafka_consumer, open_postgres_connection
from services.sink.handler import write_score_idempotent, write_transaction_idempotent
from services.sink.settings import SinkSettings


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
                for msg in consumer:
                    if shutdown.stop_requested:
                        break
                    payload: dict[str, Any] = msg.value if isinstance(msg.value, dict) else {}
                    if msg.topic == settings.valid_topic:
                        write_transaction_idempotent(conn, payload)
                    elif msg.topic == settings.scored_topic:
                        write_score_idempotent(conn, payload)
                    consumer.commit()
        finally:
            consumer.close()
            conn.close()
            logger.log("INFO", "sink_stopped", "Sink shut down cleanly")


if __name__ == "__main__":
    run()
