"""Make a person's keys for approving rollbacks. Run it on that person's own computer.

    python scripts/keys.py alice

The private file stays on that computer. Only the public file goes into config/approvers.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from palamedes.seal import new_keys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="letters, digits and dashes")
    parser.add_argument("--private-dir", type=Path, default=Path.home() / ".palamedes")
    parser.add_argument("--public-dir", type=Path, default=REPO_ROOT / "config/approvers")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9-]{1,40}", args.name):
        raise SystemExit("Use letters, digits and dashes for the name.")
    private, public = args.private_dir / f"{args.name}.key", args.public_dir / f"{args.name}.json"
    if private.exists() or public.exists():
        raise SystemExit(f"{args.name} already has keys. Remove them first if you mean to.")
    keys = new_keys()
    keys.save(private)
    keys.public.save(public)
    print(f"Private key: {private} (never share or commit it)")
    print(f"Public key:  {public}")
    print(f"Key name:    {keys.public.name}")


if __name__ == "__main__":
    main()
