"""Record a deployment event in ops.releases (Task 7.4)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from uuid import uuid4


def main() -> None:
    parser = argparse.ArgumentParser(description="Record release outcome in ops.releases")
    parser.add_argument("--part", required=True, choices=["model", "dbt", "config", "service"])
    parser.add_argument("--old-version", required=True)
    parser.add_argument("--new-version", required=True)
    parser.add_argument("--commit-sha", required=True)
    parser.add_argument("--outcome", required=True, choices=["live", "rolled_back"])
    args = parser.parse_args()

    record = {
        "release_id": str(uuid4()),
        "released_at": datetime.now(UTC).isoformat(),
        "part": args.part,
        "old_version": args.old_version,
        "new_version": args.new_version,
        "commit_sha": args.commit_sha,
        "outcome": args.outcome,
    }

    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        try:
            import psycopg  # type: ignore[import-not-found]

            with psycopg.connect(dsn) as conn:
                conn.execute(
                    """
                    INSERT INTO ops.releases (release_id, released_at, part, old_version, new_version, commit_sha, outcome)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        record["release_id"],
                        record["released_at"],
                        record["part"],
                        record["old_version"],
                        record["new_version"],
                        record["commit_sha"],
                        record["outcome"],
                    ),
                )
                conn.commit()
        except ImportError:
            print("psycopg not installed; emitted release record JSON only.", file=sys.stderr)

    print(json.dumps(record))


if __name__ == "__main__":
    main()
