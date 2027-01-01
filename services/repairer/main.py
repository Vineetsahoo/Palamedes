"""Repair service entrypoint (checks, rollback orders and sealed records when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import os

from palamedes.seal import Keys, load_keys, load_people, new_keys
from services.common import JsonLogger, ShutdownFlag
from services.common.bus import (
    SEND_TIMEOUT_SECONDS,
    create_kafka_consumer,
    create_kafka_producer,
    open_postgres_connection,
)
from services.repairer.handler import Repairer
from services.repairer.settings import RepairerSettings


def own_keys(settings: RepairerSettings, logger: JsonLogger) -> Keys:
    """The key that seals records. Made at the first start, then kept."""
    if settings.seal_key_path.exists():
        keys = load_keys(settings.seal_key_path)
    else:
        keys = new_keys()
        keys.save(settings.seal_key_path)
        logger.log("WARN", "seal_key_made", "Made a new seal key", key=keys.public.name)
    keys.public.save(settings.seal_public_path)
    return keys


def run() -> None:
    settings = RepairerSettings()
    logger = JsonLogger("repairer", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    people = load_people(settings.approvers_dir)
    logger.log(
        "INFO", "repairer_started", "Repair service started", people_who_may_approve=len(people)
    )
    if os.environ.get("PALAMEDES_LIVE") != "1":
        return

    keys = own_keys(settings, logger)
    conn = open_postgres_connection(settings.database_url)
    consumer = create_kafka_consumer(
        [settings.releases_topic], settings.kafka_bootstrap, group_id="palamedes-repairer"
    )
    producer = create_kafka_producer(settings.kafka_bootstrap)

    def _send(topic: str, key: str, value: dict[str, object]) -> None:
        producer.send(topic, key=key, value=value).get(timeout=SEND_TIMEOUT_SECONDS)

    repairer = Repairer(conn, _send, keys, people, logger, settings.control_topic)
    try:
        while not shutdown.stop_requested:
            batches = consumer.poll(timeout_ms=1000)
            for batch in batches.values():
                for msg in batch:
                    repairer.record_release(
                        msg.value, f"{msg.topic}/{msg.partition}/{msg.offset}/{msg.timestamp}"
                    )
            if batches:
                consumer.commit()
            repairer.round()
    finally:
        producer.close()
        consumer.close()
        conn.close()
        logger.log("INFO", "repairer_stopped", "Repair service shut down cleanly")


if __name__ == "__main__":
    run()
