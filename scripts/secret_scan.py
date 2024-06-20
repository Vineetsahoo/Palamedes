"""Secret scanner checking working files for accidental API keys, tokens, or .env leaks (N6)."""

from __future__ import annotations

import re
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


def scan_directory(root: Path) -> list[str]:
    """Return list of human-readable findings if any secret pattern matches."""
    findings: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == ".env":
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


def main() -> None:
    findings = scan_directory(Path("."))
    if findings:
        for item in findings:
            print(item, file=sys.stderr)
        raise SystemExit(1)
    print("Secret scan clean: 0 findings.")


if __name__ == "__main__":
    main()
