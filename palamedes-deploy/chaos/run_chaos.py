"""One-command start, stop, status, and cleanup for Chaos Mesh experiments (Task 19.1)."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

EXPERIMENTS_FILE = Path(__file__).resolve().parent / "experiments.yaml"

EXPERIMENT_DOCS: dict[str, tuple[str, str]] = {
    "kill-scorer": ("PodChaos", "kill-scorer"),
    "slow-kafka-network": ("NetworkChaos", "slow-kafka-network"),
    "memory-stress-validator": ("StressChaos", "memory-stress-validator"),
}


def build_kubectl_commands(action: str, experiment: str) -> list[list[str]]:
    """Return exact kubectl commands for start, stop, status, or cleanup."""
    if experiment != "all" and experiment not in EXPERIMENT_DOCS:
        raise ValueError(f"Unknown chaos experiment: {experiment}")

    targets = (
        list(EXPERIMENT_DOCS.items())
        if experiment == "all"
        else [(experiment, EXPERIMENT_DOCS[experiment])]
    )

    if action == "start":
        command = ["kubectl", "apply", "-f", str(EXPERIMENTS_FILE)]
        if experiment != "all":
            command += ["-l", f"palamedes.dev/experiment={experiment}"]
        return [command]
    if action in ("stop", "cleanup"):
        return [
            ["kubectl", "delete", kind, name, "-n", "palamedes", "--ignore-not-found"]
            for _, (kind, name) in targets
        ]
    if action == "status":
        return [["kubectl", "get", kind, name, "-n", "palamedes"] for _, (kind, name) in targets]
    raise ValueError(f"Unsupported action: {action}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Palamedes Chaos Mesh experiments")
    parser.add_argument("action", choices=["start", "stop", "cleanup", "status"])
    parser.add_argument("--experiment", default="all", choices=["all", *EXPERIMENT_DOCS.keys()])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    cmds = build_kubectl_commands(args.action, args.experiment)
    if args.dry_run or shutil.which("kubectl") is None:
        for cmd in cmds:
            print("DRY-RUN:" if args.dry_run else "NO-KUBECTL:", " ".join(cmd))
        return

    for cmd in cmds:
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            raise SystemExit(proc.returncode)


if __name__ == "__main__":
    main()
