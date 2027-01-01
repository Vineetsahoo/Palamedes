"""Approved H6 service restart or horizontal scale helper (Stage 17.4)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

ALLOWED_SERVICES: frozenset[str] = frozenset(
    {
        "replayer",
        "validator",
        "scorer",
        "sink",
        "detector",
        "classifier",
        "notifier",
        "fixbot",
        "repairer",
        "console",
    }
)


def build_h6_commands(service: str, action: str = "restart", replicas: int = 2) -> list[list[str]]:
    """Build exact kubectl command(s) for an approved H6 restart or scale operation."""
    if service not in ALLOWED_SERVICES:
        raise ValueError(f"Unsupported Palamedes service for H6: {service}")
    dep = f"deployment/local-palamedes-{service}"
    if action == "restart":
        return [["kubectl", "rollout", "restart", dep, "-n", "palamedes"]]
    if action == "scale":
        if replicas < 1 or replicas > 5:
            raise ValueError("H6 scale replicas must stay within 1..5")
        return [["kubectl", "scale", dep, f"--replicas={replicas}", "-n", "palamedes"]]
    raise ValueError(f"Unsupported H6 action: {action}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute approved H6 restart/scale action")
    parser.add_argument("--service", default="scorer")
    parser.add_argument("--action", default="restart", choices=["restart", "scale"])
    parser.add_argument("--replicas", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        cmds = build_h6_commands(args.service, action=args.action, replicas=args.replicas)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if args.dry_run or shutil.which("kubectl") is None:
        print(
            json.dumps(
                {
                    "status": "dry_run",
                    "commands": [" ".join(c) for c in cmds],
                }
            )
        )
        return

    for cmd in cmds:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            print(proc.stderr.strip(), file=sys.stderr)
            raise SystemExit(proc.returncode)
    print(json.dumps({"status": "applied", "commands": [" ".join(c) for c in cmds]}))


if __name__ == "__main__":
    main()
