"""Validator service entrypoint."""

from __future__ import annotations

from services.common import JsonLogger, ShutdownFlag, load_adapter_config
from services.validator.handler import ValidatorProcessor
from services.validator.settings import ValidatorSettings


def run() -> None:
    settings = ValidatorSettings()
    logger = JsonLogger("validator", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    adapter = load_adapter_config(settings.adapter_path)
    _processor = ValidatorProcessor(adapter)
    logger.log("INFO", "validator_started", "Validator service initialized")


if __name__ == "__main__":
    run()
