"""Pytest Playwright fixtures spinning up local Console + Fake Alert Server on 127.0.0.1."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Generator

import httpx
import pytest
import uvicorn

from console.app import create_app
from e2e.fake_alerts.server import create_fake_alert_app
from services.notifier.handler import AlertQueueDispatcher, JiraServiceManagementClient


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _ServerThread(threading.Thread):
    def __init__(self, app: object, port: int) -> None:
        super().__init__(daemon=True)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")  # type: ignore[arg-type]
        self.server = uvicorn.Server(config)

    def run(self) -> None:
        self.server.run()

    def stop(self) -> None:
        self.server.should_exit = True


@pytest.fixture(scope="session")
def console_url() -> Generator[str]:
    port = _free_port()
    app = create_app()
    thread = _ServerThread(app, port)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            r = httpx.get(f"{url}/healthz", timeout=1.0)
            if r.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield url
    thread.stop()


@pytest.fixture(scope="session")
def fake_alerts_url() -> Generator[str]:
    port = _free_port()
    app = create_fake_alert_app()
    thread = _ServerThread(app, port)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            r = httpx.get(f"{url}/test/alerts", timeout=1.0)
            if r.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield url
    thread.stop()


class AlertsHelper:
    """Helper exposed to Playwright scenarios to inspect and mutate fake alerts."""

    def __init__(self, base_url: str, console_url: str) -> None:
        self.base_url = base_url
        self.console_url = console_url
        self.dispatcher = AlertQueueDispatcher(
            JiraServiceManagementClient(base_url, "test-key"),
            console_url,
        )

    def dispatch_for_incident(
        self, incident_id: str, verdict: str, reasons: list[str], stage: str = "final"
    ) -> None:
        self.dispatcher.enqueue_incident(
            {
                "incident_id": incident_id,
                "verdict": verdict,
                "reasons": reasons,
                "stage": stage,
            }
        )
        self.dispatcher.flush()

    def for_incident(self, incident_id: str) -> list[dict[str, object]]:
        resp = httpx.get(f"{self.base_url}/test/alerts", timeout=2.0)
        all_alerts = resp.json()["alerts"]
        return [a for a in all_alerts if a["alias"] == incident_id]


@pytest.fixture(scope="session")
def alerts(fake_alerts_url: str, console_url: str) -> AlertsHelper:
    return AlertsHelper(fake_alerts_url, console_url)
