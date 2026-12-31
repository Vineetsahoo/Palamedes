"""The path rule in the workflow belongs to repairs, not to every pull request."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

STEP = "Run replay gate on incident and all past packs"


def gate_arguments(tmp_path: Path, branch: str, author_type: str) -> str:
    """Run the workflow's own script with stand-ins for git and python."""
    steps = yaml.safe_load(Path(".github/workflows/replay-gate.yml").read_text(encoding="utf-8"))[
        "jobs"
    ]["replay"]["steps"]
    script = next(s["run"] for s in steps if s.get("name") == STEP)
    for name, body in {"git": "echo README.md", "python": 'echo "$@"'}.items():
        tool = tmp_path / name
        tool.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        tool.chmod(0o755)
    done = subprocess.run(
        ["bash", "-e", "-c", script],
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "INCIDENT": branch,
            "BASE_REF": "main",
            "AUTHOR_TYPE": author_type,
        },
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.mark.parametrize(
    ("branch", "author_type", "checked"),
    [
        ("feat/website", "User", False),
        ("fix/h1-1a2b3c4d", "User", True),  # the branch name that the fix bot uses
        ("anything", "Bot", True),
    ],
)
def test_only_repairs_get_the_path_rule(
    tmp_path: Path, branch: str, author_type: str, checked: bool
) -> None:
    arguments = gate_arguments(tmp_path, branch, author_type)
    assert "--all-past-packs" in arguments  # the four safety checks always run
    assert ("--changed-paths README.md" in arguments) is checked
