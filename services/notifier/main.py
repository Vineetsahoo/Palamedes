"""Notifier service entrypoint (queue-first PostgreSQL + JSM dispatch loop when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
from datetime import UTC, datetime

from services.common import JsonLogger, ShutdownFlag
from services.common.bus import open_postgres_connection
from services.notifier.handler import AlertQueueDispatcher, JiraServiceManagementClient
from services.notifier.settings import NotifierSettings


def run_once_db_cycle(
    conn: object,
    client: JiraServiceManagementClient,
    logger: JsonLogger,
) -> tuple[int, int]:
    """Process unsent alerts in ops.alert_queue and poll acceptance status once."""
    delivered = 0
    updated_status = 0
    cur = conn.cursor()  # type: ignore[attr-defined]
    cur.execute(
        "SELECT incident_id::text, action, payload, attempts "
        "FROM ops.alert_queue WHERE sent_at IS NULL "
        "ORDER BY incident_id, action DESC"  # create before close
    )
    pending = cur.fetchall()
    for inc_id, action, payload_raw, attempts in pending:
        payload = json.loads(payload_raw) if isinstance(payload_raw, str) else dict(payload_raw)
        next_attempts = int(attempts) + 1
        try:
            if action == "create":
                client.create_or_update(payload)
            else:
                client.close_alert(inc_id)
            cur.execute(
                "UPDATE ops.alert_queue SET attempts = %s, sent_at = %s "
                "WHERE incident_id = %s::uuid AND action = %s",
                (next_attempts, datetime.now(UTC), inc_id, action),
            )
            delivered += 1
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            cur.execute(
                "UPDATE ops.alert_queue SET attempts = %s "
                "WHERE incident_id = %s::uuid AND action = %s",
                (next_attempts, inc_id, action),
            )
            logger.log(
                "WARN",
                "alert_delivery_delayed",
                "Alert service unreachable; queued alert will retry",
                incident_id=inc_id,
                error=str(exc),
            )

    cur.execute(
        "SELECT incident_id::text FROM ops.alert_queue "
        "WHERE action = 'create' AND sent_at IS NOT NULL AND accepted_by IS NULL"
    )
    for (inc_id,) in cur.fetchall():
        try:
            status_doc = client.get_status(inc_id)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            continue
        if status_doc:
            acc = status_doc.get("accepted_by") or status_doc.get("owner")
            if isinstance(acc, str) and acc:
                cur.execute(
                    "UPDATE ops.alert_queue SET accepted_by = %s "
                    "WHERE incident_id = %s::uuid AND action = 'create'",
                    (acc, inc_id),
                )
                updated_status += 1

    conn.commit()  # type: ignore[attr-defined]
    return delivered, updated_status


def run() -> None:
    settings = NotifierSettings()
    logger = JsonLogger("notifier", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    client = JiraServiceManagementClient(settings.jsm_base_url, settings.jsm_api_key)
    _dispatcher = AlertQueueDispatcher(client, settings.console_url)
    logger.log("INFO", "notifier_started", "Alert queue notifier initialized")

    if os.environ.get("PALAMEDES_LIVE") == "1":
        conn = open_postgres_connection(settings.database_url)
        try:
            while not shutdown.stop_requested:
                delivered, updated = run_once_db_cycle(conn, client, logger)
                if delivered or updated:
                    logger.log(
                        "INFO",
                        "alert_cycle_complete",
                        "Dispatched queued alerts and synced status",
                        delivered=delivered,
                        status_updates=updated,
                    )
                time.sleep(min(settings.poll_interval_seconds, 5))
        finally:
            conn.close()
            logger.log("INFO", "notifier_stopped", "Notifier shut down cleanly")


if __name__ == "__main__":
    run()
