"""Send and verify one test alert against Jira Service Management or local fake server (Task 10.2)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from services.notifier.handler import JiraServiceManagementClient, build_alert


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one manual test alert to JSM")
    parser.add_argument(
        "--base-url", default=os.environ.get("JSM_BASE_URL", "http://127.0.0.1:9099")
    )
    parser.add_argument(
        "--console-url", default=os.environ.get("CONSOLE_URL", "http://127.0.0.1:8080")
    )
    parser.add_argument("--incident-id", default="manual-jsm-test-01")
    args = parser.parse_args()

    api_key = os.environ.get("JSM_API_KEY", "")
    if not api_key and "127.0.0.1" not in args.base_url:
        print("JSM_API_KEY must be set in environment for non-local JSM calls.", file=sys.stderr)
        raise SystemExit(1)

    payload = build_alert(
        {
            "incident_id": args.incident_id,
            "verdict": "attack",
            "reasons": ["alert_rate_ratio", "top_account_share"],
            "stage": "preliminary",
        },
        console_url=args.console_url,
    )
    client = JiraServiceManagementClient(args.base_url, api_key)
    status = client.create_or_update(payload)
    print(f"Test alert sent cleanly (HTTP {status}) for alias={args.incident_id}")


if __name__ == "__main__":
    main()
