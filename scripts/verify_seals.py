"""Check every sealed record. Exit code 1 means that something was changed.

    python scripts/verify_seals.py --public .keys/seal.pub.json
    python scripts/verify_seals.py --public seal.pub.json --published <fingerprint you wrote down>

Without --published, records cut off at the end cannot be noticed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from palamedes.seal import check_chain, load_public


def read_chain(conn: Any) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT record FROM ops.seals ORDER BY seq").fetchall()
    return [dict(r[0]) for r in rows]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--published")
    args = parser.parse_args(argv)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("Set DATABASE_URL first.")

    import psycopg

    with psycopg.connect(dsn) as conn:
        records = read_chain(conn)
    problems = check_chain(records, load_public(args.public), args.published)
    for problem in problems:
        print(f"PROBLEM {problem}")
    if problems:
        raise SystemExit(1)
    last = records[-1]["fingerprint"] if records else "none"
    print(f"{len(records)} records, nothing changed. Last fingerprint: {last}")


if __name__ == "__main__":
    main()
