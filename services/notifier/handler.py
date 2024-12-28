"""Alert routing, queue-first delivery, status polling, and provider adapter (F28-F30, N10)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

ROUTES: dict[str, tuple[str, str]] = {
    "attack": ("fraud", "P1"),
    "pipeline_fault": ("data", "P2"),
    "bad_release": ("data", "P2"),
    "sales_rush": ("fraud", "P4"),
    "undetermined": ("fraud", "P3"),
}


def build_alert(incident: Mapping[str, object], console_url: str) -> dict[str, object]:
    """Build a safe Jira Service Management alert payload (never includes payment details)."""
    verdict = str(incident["verdict"])
    possible_attack = verdict.endswith("_and_possible_attack")
    base_verdict = verdict.replace("_and_possible_attack", "")
    team, priority = ROUTES.get(base_verdict, ("fraud", "P3"))
    if possible_attack:
        team, priority = "fraud", "P1"

    incident_id = str(incident["incident_id"])
    reasons = incident.get("reasons", [])
    reasons_text = (
        ", ".join(str(r) for r in reasons) if isinstance(reasons, (list, tuple)) else str(reasons)
    )
    stage = str(incident.get("stage", "preliminary"))

    return {
        "message": f"Palamedes: {verdict.replace('_', ' ')}"[:130],
        "alias": incident_id,
        "priority": priority,
        "tags": [team, stage],
        "details": {
            "console": f"{console_url.rstrip('/')}/incidents/{incident_id}",
            "reasons": reasons_text,
        },
    }


class AlertClient(Protocol):
    """Provider abstraction so JSM can be swapped for fake server or another provider."""

    def create_or_update(self, alert: Mapping[str, object]) -> int: ...
    def close_alert(self, alias: str) -> int: ...
    def get_status(self, alias: str) -> dict[str, object] | None: ...


class JiraServiceManagementClient:
    """HTTP adapter for Jira Service Management Alerts API v2 (or compatible fake server)."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"GenieKey {self.api_key}",
        }

    def create_or_update(self, alert: Mapping[str, object]) -> int:
        req = urllib.request.Request(
            f"{self.base_url}/v2/alerts",
            data=json.dumps(alert).encode("utf-8"),
            method="POST",
            headers=self._headers(),
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return int(resp.status)

    def close_alert(self, alias: str) -> int:
        req = urllib.request.Request(
            f"{self.base_url}/v2/alerts/{alias}/close?identifierType=alias",
            data=json.dumps({"note": "Closed by Palamedes"}).encode("utf-8"),
            method="POST",
            headers=self._headers(),
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return int(resp.status)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:  # already gone, so there is nothing left to close
                return 404
            raise

    def get_status(self, alias: str) -> dict[str, object] | None:
        req = urllib.request.Request(
            f"{self.base_url}/v2/alerts/{alias}?identifierType=alias",
            method="GET",
            headers=self._headers(),
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return dict(data) if isinstance(data, dict) else None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise


@dataclass
class QueuedAlert:
    """In-memory / DB-backed queue row matching ops.alert_queue."""

    incident_id: str
    action: str  # create or close
    payload: dict[str, object]
    attempts: int = 0
    sent_at: datetime | None = None
    accepted_by: str | None = None
    closed: bool = False


class AlertQueueDispatcher:
    """Transactional alert queue ensuring retries on outage and one alert per incident."""

    def __init__(self, client: AlertClient, console_url: str) -> None:
        self.client = client
        self.console_url = console_url
        self.queue: dict[tuple[str, str], QueuedAlert] = {}

    def enqueue_incident(self, incident: Mapping[str, object]) -> QueuedAlert:
        """Write create action for an incident without dropping updates if already queued."""
        incident_id = str(incident["incident_id"])
        payload = build_alert(incident, self.console_url)
        key = (incident_id, "create")
        existing = self.queue.get(key)
        if existing is not None:
            existing.payload = payload
            existing.sent_at = None  # resend update using same alias
            return existing
        item = QueuedAlert(incident_id=incident_id, action="create", payload=payload)
        self.queue[key] = item
        return item

    def enqueue_close(self, incident_id: str) -> QueuedAlert:
        """Queue automatic alert closure when an incident closes (F30)."""
        key = (incident_id, "close")
        if key in self.queue:
            return self.queue[key]
        item = QueuedAlert(incident_id=incident_id, action="close", payload={"alias": incident_id})
        self.queue[key] = item
        return item

    def flush(self, wall_time: datetime | None = None) -> int:
        """Attempt delivery of all unsent queued alerts; outages only delay delivery (N10)."""
        now_wall = wall_time or datetime.now(UTC)
        delivered = 0
        for item in self.queue.values():
            if item.sent_at is not None:
                continue
            item.attempts += 1
            try:
                if item.action == "create":
                    self.client.create_or_update(item.payload)
                else:
                    self.client.close_alert(item.incident_id)
                    item.closed = True
                item.sent_at = now_wall
                delivered += 1
            except urllib.error.URLError, TimeoutError, ConnectionError, OSError:
                continue
        return delivered

    def poll_statuses(self) -> dict[str, str | None]:
        """Poll alert acceptance status from JSM/fake server every 30s."""
        accepted_map: dict[str, str | None] = {}
        for (inc_id, action), item in self.queue.items():
            if action != "create" or item.sent_at is None:
                continue
            try:
                status_doc = self.client.get_status(inc_id)
            except urllib.error.URLError, TimeoutError, ConnectionError, OSError:
                continue
            if status_doc:
                acc = status_doc.get("accepted_by") or status_doc.get("owner")
                if isinstance(acc, str) and acc:
                    item.accepted_by = acc
                if status_doc.get("status") == "closed":
                    item.closed = True
            accepted_map[inc_id] = item.accepted_by
        return accepted_map
