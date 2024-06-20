"""Database migration runner applying warehouse/migrations/*.sql in order (Task 3.4)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def list_migration_files(migrations_dir: Path = Path("warehouse/migrations")) -> list[Path]:
    return sorted(migrations_dir.glob("*.sql"))


def main() -> None:
    files = list_migration_files()
    if not files:
        print("No migration files found.", file=sys.stderr)
        raise SystemExit(1)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print(f"DATABASE_URL not set; found {len(files)} migration(s): {[f.name for f in files]}")
        return
    try:
        import psycopg  # type: ignore[import-not-found]
    except ImportError:
        print("Install psycopg to apply migrations against PostgreSQL.", file=sys.stderr)
        raise SystemExit(1)
    with psycopg.connect(dsn) as conn:
        for f in files:
            conn.execute(f.read_text(encoding="utf-8"))
        conn.commit()
    print(f"Applied {len(files)} migration(s).")


if __name__ == "__main__":
    main()
