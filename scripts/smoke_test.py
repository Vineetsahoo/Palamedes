"""Deployment smoke test verifying console endpoints and health (Stage 7.3 & 11.3)."""

from __future__ import annotations

import os
import sys
import urllib.request


def main() -> None:
    base = os.environ.get("CONSOLE_URL", "http://127.0.0.1:8080").rstrip("/")
    for path in ("/healthz", "/", "/incidents", "/incidents/inc-m1-seed7", "/system"):
        with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
            if resp.status != 200:
                print(f"Smoke test failed on {path}: status {resp.status}", file=sys.stderr)
                raise SystemExit(1)
    print("Smoke test passed on all console routes.")


if __name__ == "__main__":
    main()
