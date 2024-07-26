"""Automated pre-release security, licence, workflow, and manifest check (Task 20.4)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.secret_scan import scan_directory

REQUIRED_LICENCES: tuple[str, ...] = (
    "LICENSE.md",
    "assets/fonts/anton-OFL.txt",
    "assets/fonts/grenze-gotisch-OFL.txt",
    "assets/fonts/stix-two-text-OFL.txt",
)

USES_PATTERN = re.compile(r"uses:\s*([^\s#]+)")
FULL_SHA_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")


def verify_workflows(workflows_dir: Path) -> list[str]:
    errors: list[str] = []
    for wf in sorted(workflows_dir.glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if "pull_request_target" in text:
            errors.append(f"Forbidden pull_request_target in {wf}")
        if "permissions:" not in text or "contents: read" not in text:
            errors.append(f"Missing least-privilege 'permissions: contents: read' in {wf}")
        for match in USES_PATTERN.finditer(text):
            ref = match.group(1)
            if not FULL_SHA_PATTERN.match(ref):
                errors.append(f"Third-party action not pinned to 40-char commit SHA in {wf}: {ref}")
    return errors


def main() -> None:
    failures: list[str] = []

    secret_findings = scan_directory(REPO_ROOT)
    failures.extend(secret_findings)

    for rel in REQUIRED_LICENCES:
        if not (REPO_ROOT / rel).exists():
            failures.append(f"Missing required licence file: {rel}")

    failures.extend(verify_workflows(REPO_ROOT / ".github" / "workflows"))
    failures.extend(verify_workflows(REPO_ROOT / "palamedes-deploy" / ".github" / "workflows"))

    if shutil.which("kubectl") is not None:
        overlays_dir = REPO_ROOT / "palamedes-deploy" / "overlays"
        for overlay in sorted(p for p in overlays_dir.iterdir() if p.is_dir()):
            proc = subprocess.run(
                ["kubectl", "kustomize", str(overlay)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                failures.append(f"kubectl kustomize failed on {overlay.name}: {proc.stderr.strip()}")

    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        raise SystemExit(1)

    print(
        "Release check PASSED: secrets clean, licences present, workflows SHA-pinned, Kustomize valid."
    )


if __name__ == "__main__":
    main()
