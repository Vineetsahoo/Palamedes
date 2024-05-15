"""Fix bot service entrypoint."""

from __future__ import annotations

from services.common import JsonLogger, ShutdownFlag
from services.fixbot.settings import FixbotSettings


def run() -> None:
    settings = FixbotSettings()
    logger = JsonLogger("fixbot", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    logger.log("INFO", "fixbot_started", "Fix bot initialized with branch/PR-only scope")


if __name__ == "__main__":
    run()
