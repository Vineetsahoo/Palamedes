"""Watchdog script alerting if Palamedes stops producing evidence for 10+ minutes (Task 10.4)."""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from palamedes.schema import parse_utc_timestamp
from services.notifier.handler import JiraServiceManagementClient


def check_silence(
    last_evidence_at: datetime, wall_now: datetime, max_silence_minutes: int = 10
) -> bool:
    """Return True if Palamedes has been silent longer than max_silence_minutes."""
    return (wall_now - last_evidence_at) > timedelta(minutes=max_silence_minutes)


def latest_evidence_at(conn: Any) -> datetime | None:
    """Return when the newest evidence window ended, or None when there is none yet."""
    row = conn.execute("SELECT max(window_end) FROM ops.evidence").fetchone()
    return row[0] if row else None


def _last_evidence_from_environment() -> datetime | None:
    last_iso = os.environ.get("LAST_EVIDENCE_AT")
    if last_iso:
        return parse_utc_timestamp(last_iso)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        return None
    import psycopg

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        return latest_evidence_at(conn)


def main() -> None:
    base_url = os.environ.get("JSM_BASE_URL", "http://127.0.0.1:9099")
    api_key = os.environ.get("JSM_API_KEY", "")
    client = JiraServiceManagementClient(base_url, api_key)
    last_dt = _last_evidence_from_environment()
    if last_dt is None:
        print(
            "No evidence time available (set DATABASE_URL or LAST_EVIDENCE_AT); nothing to check."
        )
        return
    now_dt = datetime.now(UTC)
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
