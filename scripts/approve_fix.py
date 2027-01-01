"""Read one rollback and sign it with your own key.

python scripts/approve_fix.py                          # list what waits
python scripts/approve_fix.py <repair id> --key ~/.palamedes/alice.key
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from palamedes.rollback import read_fix
from palamedes.seal import approve, load_keys

WAITING = """
SELECT r.repair_id::text, r.fix, r.fix_fingerprint, r.gate_passed, r.gate_report, i.verdict,
       (SELECT count(*) FROM ops.approvals a WHERE a.fix_fingerprint = r.fix_fingerprint)
FROM ops.repairs r JOIN ops.incidents i ON i.incident_id = r.incident_id
WHERE r.fix IS NOT NULL AND r.applied_at IS NULL
"""


def describe(row: tuple[Any, ...]) -> str:
    repair_id, raw, _, passed, report, verdict, signed = row
    numbers = (report or {}).get("numbers", {})
    lines = [
        f"Repair {repair_id}",
        f"  {read_fix(raw)}",
        f"  Verdict: {verdict.replace('_', ' ')}",
        f"  Live check: {'passed' if passed else 'not passed' if passed is False else 'running'}",
    ]
    if numbers:
        lines.append(
            f"  On {numbers['payments']} payments: {numbers['alerts']} alerts now, "
            f"{numbers['older_alerts']} with the older version, {numbers['linked']} of them linked"
        )
    return "\n".join([*lines, f"  Signatures so far: {signed}"])


def sign(conn: Any, repair_id: str, key_path: Path, shown: str) -> str:
    """Sign the fix with the fingerprint that the person saw, if it is still the stored one."""
    row = conn.execute(WAITING + " AND r.repair_id = %s::uuid", (repair_id,)).fetchone()
    if row is None:
        raise SystemExit("There is no such rollback waiting.")
    fix = read_fix(row[1])
    if not fix.fingerprint == row[2] == shown:
        raise SystemExit("The stored fix was changed. Do not sign it.")
    if not row[3]:
        raise SystemExit("The live check has not passed, so there is nothing to sign yet.")
    keys = load_keys(key_path)
    conn.execute(
        "INSERT INTO ops.approvals (fix_fingerprint, signed_by, approval) "
        "VALUES (%s, %s, %s::json) ON CONFLICT DO NOTHING",
        (fix.fingerprint, keys.public.name, json.dumps(approve(fix.fingerprint, keys))),
    )
    conn.commit()
    return keys.public.name


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repair_id", nargs="?")
    parser.add_argument("--key", type=Path, help="your private key file")
    parser.add_argument("--yes", action="store_true", help="do not ask again")
    args = parser.parse_args(argv)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("Set DATABASE_URL first.")

    import psycopg

    with psycopg.connect(dsn) as conn:
        waiting = conn.execute(WAITING).fetchall()
        if args.repair_id is None:
            print("\n\n".join(describe(r) for r in waiting) or "No rollback waits.")
            return
        row = next((r for r in waiting if r[0] == args.repair_id), None)
        if row is None:
            raise SystemExit("There is no such rollback waiting.")
        print(describe(row))
        if args.key is None:
            raise SystemExit("Add --key with your private key file to sign.")
        if not args.yes and input("Sign this rollback? Type yes: ").strip().lower() != "yes":
            raise SystemExit("Not signed.")
        print(f"Signed by {sign(conn, args.repair_id, args.key, read_fix(row[1]).fingerprint)}.")


if __name__ == "__main__":
    main()
