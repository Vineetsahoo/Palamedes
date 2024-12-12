"""Validator service entrypoint (supports live Kafka worker mode when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os
from typing import Any

from services.common import JsonLogger, ShutdownFlag, load_adapter_config
from services.common.bus import MAX_QUOTED_CHARS, run_kafka_worker
from services.validator.handler import ValidatorProcessor
from services.validator.settings import ValidatorSettings

MAX_DLQ_BYTES = 400_000  # Kafka refuses records above 1 MB


def _fit_rejected(out: dict[str, Any]) -> dict[str, Any]:
    """Shorten a huge rejected message, because a refused DLQ record would stop the worker."""
    try:
        if len(json.dumps(out)) <= MAX_DLQ_BYTES:
            return out
        quoted = json.dumps(out["raw_payload"], ensure_ascii=False)[:MAX_QUOTED_CHARS]
    except RecursionError:
        quoted = "nested too deeply"
    return {**out, "raw_payload": {"shortened_message": quoted}}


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
            if topic == settings.dlq_topic:
                out = _fit_rejected(dict(out))
            # A rejected id can be any text, even text that cannot be encoded.
            key = ascii(str(payload.get("event_id", "unknown")))[1:-1][:100]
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
