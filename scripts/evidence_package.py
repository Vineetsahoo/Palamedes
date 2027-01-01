"""Give one incident to an auditor: signed by the sender, locked for the auditor only.

    python scripts/evidence_package.py new-reader auditor                  # the auditor runs this
    python scripts/evidence_package.py lock <incident id> --reader auditor.public.json \\
        --key ~/.palamedes/alice.key
    python scripts/evidence_package.py open package.json --key auditor.key \\
        --seal-public seal.pub.json --people approvers/

The package holds the whole chain of sealed records up to today and the alerts of this incident
with their accounts. The sender signs all of it. Opening checks the sender and every seal.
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

from palamedes.envelope import load_reader, lock, new_reader, read_public, unlock
from palamedes.seal import (
    canonical,
    check_chain,
    check_content,
    load_keys,
    load_people,
    load_public,
    sign_content,
)

ALERTS = """
SELECT s.event_id, t.event_time::text, t.from_account, t.to_account, s.score, s.model_version
FROM ops.scores s
JOIN raw.transactions t ON t.event_id = s.event_id
JOIN ops.incidents i ON i.incident_id = %s::uuid
WHERE s.revision = 1 AND NOT s.is_shadow AND s.is_alert AND s.scored_at >= i.opened_at
  AND s.scored_at <= coalesce(i.closed_at, now())
ORDER BY t.event_time
"""


def collect(conn: Any, incident_id: str) -> dict[str, Any]:
    found = conn.execute(
        "SELECT 1 FROM ops.incidents WHERE incident_id = %s::uuid", (incident_id,)
    ).fetchone()
    if found is None:
        raise SystemExit("There is no such incident.")
    names = ("event_id", "event_time", "from_account", "to_account", "score", "model_version")
    return {
        "incident_id": incident_id,
        "records": [r[0] for r in conn.execute("SELECT record FROM ops.seals ORDER BY seq")],
        "alerts": [
            dict(zip(names, (str(v) for v in row), strict=True))
            for row in conn.execute(ALERTS, (incident_id,))
        ],
    }


def open_package(
    package: dict[str, str], key: Path, seal_public: Path, people: Path
) -> dict[str, Any]:
    """Unlock and check. Raises SystemExit when the sender or a seal is not good."""
    signed: dict[str, Any] = json.loads(unlock(package, load_reader(key), package["purpose"]))
    if not check_content(signed, load_people(people)):
        raise SystemExit("Do not trust this package: no known person signed it")
    content: dict[str, Any] = signed["content"]
    if package["purpose"] != f"incident/{content['incident_id']}":
        raise SystemExit("Do not trust this package: it is about another incident")
    problems = check_chain(content["records"], load_public(seal_public))
    if problems or not content["records"]:
        raise SystemExit("Do not trust this package: " + "; ".join(problems or ["no records"]))
    return content


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("new-reader")
    make.add_argument("name")
    close = commands.add_parser("lock")
    close.add_argument("incident_id")
    close.add_argument("--reader", type=Path, required=True)
    close.add_argument("--key", type=Path, required=True, help="the sender's private key")
    close.add_argument("--out", type=Path, default=Path("package.json"))
    see = commands.add_parser("open")
    see.add_argument("package", type=Path)
    see.add_argument("--key", type=Path, required=True)
    see.add_argument("--seal-public", type=Path, required=True)
    see.add_argument("--people", type=Path, required=True, help="folder with public keys")
    args = parser.parse_args(argv)

    if args.command == "new-reader":
        reader = new_reader()
        reader.save(Path(f"{args.name}.key"))
        public = Path(f"{args.name}.public.json")
        public.write_text(json.dumps(reader.public.as_dict(), indent=2) + "\n", encoding="utf-8")
        print(f"Keep {args.name}.key secret. Send {public} to the bank.")
    elif args.command == "lock":
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            raise SystemExit("Set DATABASE_URL first.")
        import psycopg

        with psycopg.connect(dsn) as conn:
            content = collect(conn, args.incident_id)
        reader_public = read_public(json.loads(args.reader.read_text(encoding="utf-8")))
        signed = sign_content(content, load_keys(args.key))
        package = lock(canonical(signed), reader_public, f"incident/{args.incident_id}")
        args.out.write_text(json.dumps(package) + "\n", encoding="utf-8")
        print(f"{args.out}: {len(content['records'])} records, {len(content['alerts'])} alerts")
    else:
        package = json.loads(args.package.read_text(encoding="utf-8"))
        content = open_package(package, args.key, args.seal_public, args.people)
        print(f"The sender is known and every seal is good. Incident {content['incident_id']}:")
        for record in content["records"]:
            print(f"  {record['body']['sealed_at']}  {record['body']['subject']}")
        print(f"  {len(content['alerts'])} alerts with their accounts")


if __name__ == "__main__":
    main()
