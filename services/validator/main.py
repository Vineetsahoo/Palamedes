"""Validator service entrypoint (supports live Kafka worker mode when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import os
from typing import Any

from services.common import JsonLogger, ShutdownFlag, load_adapter_config
from services.common.bus import run_kafka_worker
from services.validator.handler import ValidatorProcessor
from services.validator.settings import ValidatorSettings


def run() -> None:
    settings = ValidatorSettings()
    logger = JsonLogger("validator", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    adapter = load_adapter_config(settings.adapter_path)
    processor = ValidatorProcessor(adapter)
    logger.log("INFO", "validator_started", "Validator service initialized")

    if os.environ.get("PALAMEDES_LIVE") == "1":

        def _handle(
            payload: dict[str, Any], _hdrs: dict[str, str]
        ) -> list[tuple[str, str, dict[str, Any]]]:
            topic, out = processor.process_one(payload)
            key = str(payload.get("event_id", "unknown"))
            return [(topic, key, dict(out))]

        run_kafka_worker(
            service_name="validator",
            topics=[settings.raw_topic],
            group_id="palamedes-validator",
            handler_fn=_handle,
            bootstrap_servers=settings.kafka_bootstrap,
            logger=logger,
        )


if __name__ == "__main__":
    run()
