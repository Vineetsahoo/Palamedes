"""Watchdog script alerting if Palamedes stops producing evidence for 10+ minutes (Task 10.4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import sys

from services.notifier.handler import JiraServiceManagementClient


def check_silence(last_evidence_at: datetime, wall_now: datetime, max_silence_minutes: int = 10) -> bool:
    """Return True if Palamedes has been silent longer than max_silence_minutes."""
    return (wall_now - last_evidence_at) > timedelta(minutes=max_silence_minutes)


def main() -> None:
    base_url = os.environ.get("JSM_BASE_URL", "http://127.0.0.1:9099")
    api_key = os.environ.get("JSM_API_KEY", "")
    client = JiraServiceManagementClient(base_url, api_key)
    last_iso = os.environ.get("LAST_EVIDENCE_AT")
    if not last_iso:
        print("LAST_EVIDENCE_AT not set; assuming healthy dry-run.")
        return
    last_dt = datetime.fromisoformat(last_iso.replace("Z", "+00:00"))
    now_dt = datetime.now(timezone.utc)
    if check_silence(last_dt, now_dt):
        client.create_or_update(
            {
                "message": "Palamedes Watchdog: no evidence recorded for >10 minutes",
                "alias": "palamedes-watchdog-silence",
                "priority": "P1",
                "tags": ["watchdog", "data"],
            }
        )
        print("Watchdog alert emitted.", file=sys.stderr)
        raise SystemExit(1)
    print("Watchdog check OK.")


if __name__ == "__main__":
    main()
