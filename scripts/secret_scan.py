"""Secret scanner checking working files and Git history for leaks (N6, SECURITY.md)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub Token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("Private Key Header", re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("GenieKey Header Literal", re.compile(r"GenieKey\s+[A-Za-z0-9\-_]{16,}")),
)

SKIP_DIRS: frozenset[str] = frozenset(
    {".git", ".venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", "node_modules"}
)


def _is_git_ignored(root: Path, path: Path) -> bool:
    if shutil.which("git") is None or not (root / ".git").exists():
        return False
    proc = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-q", str(path)],
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


def scan_directory(root: Path) -> list[str]:
    """Return list of human-readable findings if any secret pattern matches working files."""
    findings: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == ".env":
            if not _is_git_ignored(root, path):
                findings.append(f"Forbidden committed .env file: {path}")
            continue
        if path.suffix in {".webp", ".jpg", ".png", ".woff2", ".parquet", ".pdf", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(f"{label} detected in {path}")
    return findings


def scan_git_history(root: Path) -> list[str]:
    """Scan full Git commit history for secret literals or committed .env files."""
    if shutil.which("git") is None or not (root / ".git").exists():
        return []
    findings: list[str] = []
    files_proc = subprocess.run(
        ["git", "-C", str(root), "log", "--all", "--pretty=format:", "--name-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    if files_proc.returncode == 0:
        for line in files_proc.stdout.splitlines():
            name = line.strip()
            if name == ".env" or name.endswith("/.env"):
                findings.append(f"Forbidden .env found in Git history: {name}")

    diff_proc = subprocess.run(
        ["git", "-C", str(root), "log", "--all", "-p", "--no-color"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if diff_proc.returncode == 0:
        for line in diff_proc.stdout.splitlines():
            if not line.startswith("+") or line.startswith("+++"):
                continue
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(f"{label} detected in Git history diff")
                    break
    return findings


def main() -> None:
    root = Path(".")
    findings = scan_directory(root) + scan_git_history(root)
    if findings:
        for item in findings:
            print(item, file=sys.stderr)
        raise SystemExit(1)
    print("Secret scan clean (working files + Git history): 0 findings.")


if __name__ == "__main__":
    main()
