"""Replayer service entrypoint (produces tx.raw to Kafka when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os

import pandas as pd

from services.common import JsonLogger, ShutdownFlag, build_trace_headers
from services.common.bus import create_kafka_producer, kafka_headers_from_mapping
from services.replayer.handler import replay_in_order, row_to_raw_event
from services.replayer.settings import ReplayerSettings


def run() -> None:
    settings = ReplayerSettings()
    logger = JsonLogger("replayer", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()

    if not settings.input_path.exists():
        logger.log(
            "ERROR", "input_missing", "Replay dataset file not found", path=str(settings.input_path)
        )
        return

    df = pd.read_parquet(settings.input_path)
    events = (row_to_raw_event(rec) for rec in df.to_dict(orient="records"))

    if os.environ.get("PALAMEDES_LIVE") == "1":
        producer = create_kafka_producer(settings.kafka_bootstrap)
        headers = kafka_headers_from_mapping(build_trace_headers())

        def _emit_live(payload: dict[str, object]) -> None:
            producer.send(
                settings.raw_topic,
                key=str(payload["event_id"]),
                value=payload,
                headers=headers,
            )

        try:
            emitted = replay_in_order(
                events,
                speed=settings.speed,
                emit=_emit_live,
                should_stop=lambda: shutdown.stop_requested,
            )
            producer.flush()
        finally:
            producer.close()
    else:
        emitted = replay_in_order(
            events,
            speed=settings.speed,
            emit=lambda payload: None,
            should_stop=lambda: shutdown.stop_requested,
        )

    logger.log(
        "INFO",
        "replay_complete",
        "Finished replaying transactions",
        count=emitted,
        speed=settings.speed,
    )
    _ = json.dumps({"emitted": emitted})


if __name__ == "__main__":
    run()
