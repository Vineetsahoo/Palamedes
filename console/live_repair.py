"""What the live repair of an incident has done so far, read from PostgreSQL. Nothing is changed here.

Signing happens with scripts/approve_fix.py on each person's own computer. The console has no login
and holds no private key, so it can only show who signed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import Any

from palamedes.rollback import read_fix
from palamedes.seal import check_chain, load_public

NEEDED = 2
MOST_RECORDS = 100  # checked on every refresh; scripts/verify_seals.py checks a longer chain


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    state: str  # done, waiting or failed
    at: str | None = None


@dataclass(frozen=True)
class LiveRepair:
    repair_id: str
    fix: str
    steps: tuple[Step, ...]
    signatures: int
    can_sign: bool


REPAIRS = """
SELECT DISTINCT ON (r.incident_id) r.incident_id::text, r.repair_id::text, r.fix, r.proposed_at,
       r.gate_passed, r.gate_report, r.approved_at, r.applied_at, r.finished_at, r.outcome,
       r.corrected,
       (SELECT count(*) FROM ops.approvals a WHERE a.fix_fingerprint = r.fix_fingerprint)
FROM ops.repairs r WHERE r.fix IS NOT NULL
ORDER BY r.incident_id, r.proposed_at DESC
"""


def _clock(value: Any) -> str | None:
    return value.astimezone(UTC).strftime("%d %b %Y, %H:%M:%S UTC") if value else None


def build(row: tuple[Any, ...]) -> LiveRepair:
    """Turn one row into five plain steps."""
    _, repair_id, raw, proposed, passed, report, approved, applied, finished = row[:9]
    outcome, corrected, signatures = row[9:]
    fix = read_fix(raw)
    numbers = (report or {}).get("numbers", {})
    compared = (
        f"On {numbers['payments']:,} payments the new version raised {numbers['alerts']:,} alerts "
        f"and the older one {numbers['older_alerts']:,}. {numbers['linked']:,} alerts that both "
        "raise are linked through shared accounts, and they stay."
        if numbers
        else "Waits for more payments that both versions judged."
    )
    steps = (
        Step("Fix written", f"{fix}.", "done", _clock(proposed)),
        Step(
            "Both versions compared",
            compared,
            {True: "done", False: "failed", None: "waiting"}[passed],
        ),
        Step(
            "Signed by two people",
            "Two known people signed this exact fix."
            if approved
            else f"{signatures} received. Two known people must sign. The scorer checks them itself.",
            "done" if approved else "waiting",
            _clock(approved),
        ),
        Step(
            "Scorer went back",
            f"Runs {fix.good} again, without a restart."
            if applied
            else "Happens only after both signatures.",
            "done" if applied else "waiting",
            _clock(applied),
        ),
        Step(
            "Checked again",
            {
                "recovered": f"False alerts are back to normal. {corrected or 0:,} scores corrected, "
                "and the wrong ones are kept beside them.",
                "not_recovered": "False alerts did not go back to normal. A person has to look.",
            }.get(str(outcome), "Needs 500 payments after the rollback."),
            {"recovered": "done", "not_recovered": "failed"}.get(str(outcome), "waiting"),
            _clock(finished),
        ),
    )
    can_sign = bool(passed) and not approved and int(signatures) < NEEDED
    return LiveRepair(repair_id, str(fix), steps, int(signatures), can_sign)


def load(conn: Any) -> dict[str, LiveRepair]:
    cur = conn.cursor()
    cur.execute(REPAIRS)
    repairs = {}
    for row in cur.fetchall():
        try:
            repairs[str(row[0])] = build(row)
        except (ValueError, KeyError) as exc:  # one odd row must not hide every incident
            step = Step("The stored fix cannot be read", f"Do not sign it. {exc}", "failed")
            repairs[str(row[0])] = LiveRepair(str(row[1]), "unknown", (step,), 0, False)
    return repairs


def seal_line(conn: Any) -> str:
    """One sentence about the sealed records, checked with the public key when it is here."""
    cur = conn.cursor()
    cur.execute("SELECT record FROM ops.seals ORDER BY seq LIMIT %s", (MOST_RECORDS + 1,))
    records = [row[0] for row in cur.fetchall()]
    if not records:
        return "No step is sealed yet."
    if len(records) > MOST_RECORDS:
        return f"More than {MOST_RECORDS} sealed records. Check them with scripts/verify_seals.py."
    count = f"{len(records):,} sealed records"
    where = os.environ.get("PALAMEDES_SEAL_PUBLIC", ".keys/seal.pub.json")
    try:
        problems = check_chain(records, load_public(Path(where)))
    except ImportError, OSError, ValueError, KeyError:
        return (
            f"{count}. Not checked here, because the public key or the signing package is missing."
        )
    if problems:
        return f"CHANGED RECORDS: {len(problems)} problems in {count}. First: {problems[0]}."
    return f"{count}, all three signatures good on each."
