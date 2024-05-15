"""Notifier service entrypoint."""

from __future__ import annotations

from services.common import JsonLogger, ShutdownFlag
from services.notifier.handler import AlertQueueDispatcher, JiraServiceManagementClient
from services.notifier.settings import NotifierSettings


def run() -> None:
    settings = NotifierSettings()
    logger = JsonLogger("notifier", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    client = JiraServiceManagementClient(settings.jsm_base_url, settings.jsm_api_key)
    _dispatcher = AlertQueueDispatcher(client, settings.console_url)
    logger.log("INFO", "notifier_started", "Alert queue notifier initialized")


if __name__ == "__main__":
    run()
