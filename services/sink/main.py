"""Sink service entrypoint."""

from __future__ import annotations

from services.common import JsonLogger, ShutdownFlag
from services.sink.settings import SinkSettings


def run() -> None:
    settings = SinkSettings()
    logger = JsonLogger("sink", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    logger.log("INFO", "sink_started", "Idempotent Postgres sink initialized")


if __name__ == "__main__":
    run()
