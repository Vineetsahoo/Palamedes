"""Repair steps after the fix bot wrote down a rollback. PostgreSQL holds the state of each step.

Every step is safe to repeat: after a crash the next round starts where the last commit ended.
A step and its sealed record are saved together or not at all.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from palamedes.concentration import AlertAccounts, linked_groups
from palamedes.evidence import NORMAL_ALERT_RATE
from palamedes.rollback import (
    RECOVERY_PAYMENTS,
    Fix,
    Scored,
    alerts_outside_groups,
    live_check,
    read_fix,
    recovered,
)
from palamedes.seal import Keys, PublicKeys, check_approvals, seal_record
from services.common import JsonLogger

CHAIN_LOCK = 5_204_204  # one writer at a time, so the chain never splits
RESEND_SECONDS = 30.0

Send = Callable[[str, str, dict[str, Any]], None]


def append_seal(conn: Any, keys: Keys, subject: str, body: Mapping[str, Any]) -> bool:
    """Add one record to the chain, once for each subject. The caller commits."""
    cur = conn.cursor()
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (CHAIN_LOCK,))
    cur.execute("SELECT 1 FROM ops.seals WHERE subject = %s", (subject,))
    if cur.fetchone():
        return False
    cur.execute("SELECT seq, record FROM ops.seals ORDER BY seq DESC LIMIT 1")
    last = cur.fetchone()
    seq, previous = (int(last[0]) + 1, last[1]) if last else (1, None)
    record = seal_record(
        {"seq": seq, "sealed_at": datetime.now(UTC).isoformat(), "subject": subject, **body},
        previous,
        keys,
    )
    cur.execute(
        "INSERT INTO ops.seals (seq, subject, record) VALUES (%s, %s, %s::json)",
        (seq, subject, json.dumps(record)),
    )
    return True


def _pairs(rows: list[tuple[Any, ...]]) -> tuple[AlertAccounts, ...]:
    return tuple((str(sender), str(receiver)) for sender, receiver in rows)


class Repairer:
    """Checks, passes on, watches, corrects and seals. It can never approve."""

    def __init__(
        self,
        conn: Any,
        send: Send,
        keys: Keys,
        people: list[PublicKeys],
        logger: JsonLogger,
        control_topic: str = "ops.control",
    ) -> None:
        self.conn = conn
        self.send = send
        self.keys = keys
        self.people = people
        self.logger = logger
        self.control_topic = control_topic
        self._sent_at: dict[str, float] = {}

    def round(self) -> None:
        """One pass over everything that waits for a next step."""
        self.seal_incidents()
        self.check_new_fixes()
        self.pass_on_approved_fixes()
        self.watch_rollbacks()

    def _rows(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
        cur = self.conn.cursor()
        cur.execute(sql, params)
        return list(cur.fetchall())

    def _do(self, sql: str, params: tuple[object, ...]) -> int:
        cur = self.conn.cursor()
        cur.execute(sql, params)
        return int(cur.rowcount)

    # ---- what happened -----------------------------------------------------------------------

    def record_release(self, message: Mapping[str, Any], message_id: str) -> None:
        """Store a release or a rollback that the scorer announced."""
        needed = ("part", "old_version", "new_version", "outcome")
        if any(not isinstance(message.get(name), str) for name in needed):
            self.logger.log("WARN", "release_unclear", "Ignored an incomplete release message")
            return
        fingerprint = message.get("fix_fingerprint")
        # A restarted scorer announces the same release again, and that is still one release.
        name = (
            f"live/{message.get('release_id')}/{message['new_version']}"
            if message["outcome"] == "live"
            else message_id
        )
        new = self._do(
            """
            INSERT INTO ops.releases (
              release_id, released_at, part, old_version, new_version, commit_sha, outcome
            ) VALUES (%s, now(), %s, %s, %s, %s, %s) ON CONFLICT (release_id) DO NOTHING
            """,
            (
                str(uuid5(NAMESPACE_URL, name)),
                *(message[n] for n in needed[:3]),
                str(message.get("commit_sha", "unknown")),
                message["outcome"],
            ),
        )
        if new and message["outcome"] == "live":
            append_seal(
                self.conn,
                self.keys,
                f"release/{name}",
                {"kind": "release", "release": {k: str(v) for k, v in message.items()}},
            )
        if message["outcome"] == "rolled_back" and isinstance(fingerprint, str):
            self._mark_applied(fingerprint)
        self.conn.commit()

    def _mark_applied(self, fingerprint: str) -> None:
        changed = self._do(
            "UPDATE ops.repairs SET applied_at = now() "
            "WHERE fix_fingerprint = %s AND applied_at IS NULL AND approved_at IS NOT NULL",
            (fingerprint,),
        )
        if changed:
            append_seal(
                self.conn,
                self.keys,
                f"rollback/{fingerprint}",
                {"kind": "rollback", "fix_fingerprint": fingerprint},
            )
            self.logger.log("INFO", "rollback_done", "The scorer went back", fix=fingerprint)

    def seal_incidents(self) -> None:
        """Seal each new verdict of an incident, with the numbers behind it."""
        rows = self._rows(
            """
            SELECT i.incident_id::text, i.verdict, i.closed_at, i.opened_at, i.reasons, e.metrics
            FROM ops.incidents i
            LEFT JOIN LATERAL (
              SELECT metrics FROM ops.evidence WHERE incident_id = i.incident_id
              ORDER BY window_start DESC LIMIT 1
            ) e ON true
            WHERE NOT EXISTS (
              SELECT 1 FROM ops.seals s WHERE s.subject = 'incident/' || i.incident_id || '/'
                || i.verdict || CASE WHEN i.closed_at IS NULL THEN '' ELSE '/closed' END
            )
            ORDER BY i.opened_at
            """
        )
        for incident_id, verdict, closed_at, opened_at, reasons, metrics in rows:
            append_seal(
                self.conn,
                self.keys,
                f"incident/{incident_id}/{verdict}{'/closed' if closed_at else ''}",
                {
                    "kind": "incident",
                    "incident_id": incident_id,
                    "verdict": verdict,
                    "opened_at": opened_at.isoformat(),
                    "closed_at": closed_at.isoformat() if closed_at else None,
                    "reasons": reasons,
                    "evidence": metrics,
                },
            )
        self.conn.commit()

    # ---- is the fix good? ---------------------------------------------------------------------

    def _scored_by(self, fix: Fix) -> Scored:
        """Everything that the bad version scored and the older one judged beside it."""
        where = "s.release_id = %s AND s.model_version = %s AND s.revision = 1 AND NOT s.is_shadow"
        these = (fix.release_id, fix.bad.model)
        (counts,) = self._rows(
            f"SELECT count(*), count(*) FILTER (WHERE older_is_alert IS NULL) "
            f"FROM ops.scores s WHERE {where}",
            these,
        )
        raised = self._rows(
            f"SELECT t.from_account, t.to_account, s.is_alert, coalesce(s.older_is_alert, false) "
            f"FROM ops.scores s JOIN raw.transactions t ON t.event_id = s.event_id "
            f"WHERE {where} AND (s.is_alert OR s.older_is_alert) ORDER BY s.scored_at",
            these,
        )
        live = [r for r in raised if r[2]]
        return Scored(
            payments=int(counts[0]),
            older_missing=int(counts[1]),
            alerts=_pairs([r[:2] for r in live]),
            also_older=tuple(bool(r[3]) for r in live),
            older_alerts=_pairs([r[:2] for r in raised if r[3]]),
        )

    def check_new_fixes(self) -> None:
        """Compare both versions on the payments that the bad release scored."""
        rows = self._rows(
            """
            SELECT repair_id::text, fix, gate_report FROM ops.repairs
            WHERE fix IS NOT NULL AND gate_passed IS NULL
            """
        )
        for repair_id, raw, report in rows:
            fix = read_fix(raw)
            scored = self._scored_by(fix)
            checks = live_check(scored, NORMAL_ALERT_RATE)
            passed = all(checks.values())
            if not passed and scored.payments < RECOVERY_PAYMENTS:
                continue  # too early to say no: more payments are on their way
            numbers = {
                "payments": scored.payments,
                "alerts": len(scored.alerts),
                "older_alerts": len(scored.older_alerts),
                "both": len(scored.kept),
                "linked": sum(map(len, linked_groups(scored.kept))),
                "false_alerts": len(scored.alerts) - len(scored.kept),
                "older_false_alerts": alerts_outside_groups(scored.older_alerts),
            }
            self._do(
                "UPDATE ops.repairs SET gate_passed = %s, gate_report = %s::jsonb "
                "WHERE repair_id = %s::uuid",
                (
                    passed,
                    json.dumps({**(report or {}), "checks": checks, "numbers": numbers}),
                    repair_id,
                ),
            )
            append_seal(
                self.conn,
                self.keys,
                f"check/{fix.fingerprint}",
                {
                    "kind": "live_check",
                    "fix": fix.as_dict(),
                    "fix_fingerprint": fix.fingerprint,
                    "passed": passed,
                    "checks": checks,
                    "numbers": numbers,
                },
            )
            self.logger.log(
                "INFO", "live_check", "Compared both versions", passed=passed, **numbers
            )
        self.conn.commit()

    # ---- people decide -------------------------------------------------------------------------

    def pass_on_approved_fixes(self) -> None:
        """Hand a fix to the scorer when two known people signed it. The scorer checks again."""
        rows = self._rows(
            "SELECT repair_id::text, fix, approved_at FROM ops.repairs "
            "WHERE gate_passed AND fix IS NOT NULL AND applied_at IS NULL AND outcome IS NULL"
        )
        for repair_id, raw, approved_at in rows:
            fix = read_fix(raw)
            approvals = [
                r[0]
                for r in self._rows(
                    "SELECT approval FROM ops.approvals WHERE fix_fingerprint = %s "
                    "ORDER BY approved_at",
                    (fix.fingerprint,),
                )
            ]
            if not check_approvals(fix.fingerprint, approvals, self.people):
                continue
            if approved_at is None:
                self._do(
                    "UPDATE ops.repairs SET approved_at = now() WHERE repair_id = %s::uuid",
                    (repair_id,),
                )
                append_seal(
                    self.conn,
                    self.keys,
                    f"approval/{fix.fingerprint}",
                    {
                        "kind": "approval",
                        "fix_fingerprint": fix.fingerprint,
                        "approvals": approvals,
                    },
                )
                self.conn.commit()
            # Sent again until the scorer confirms. Doing it twice changes nothing.
            last = self._sent_at.get(fix.fingerprint)
            if last is None or time.monotonic() - last >= RESEND_SECONDS:
                self.send(
                    self.control_topic,
                    fix.release_id,
                    {"fix": fix.as_dict(), "approvals": approvals},
                )
                self._sent_at[fix.fingerprint] = time.monotonic()
                self.logger.log("WARN", "rollback_sent", "Two people signed", fix=str(fix))
        self.conn.commit()

    # ---- did it work? ---------------------------------------------------------------------------

    def watch_rollbacks(self) -> None:
        """After 500 more payments, decide whether it worked, and correct the wrong scores."""
        rows = self._rows(
            "SELECT repair_id::text, fix FROM ops.repairs "
            "WHERE applied_at IS NOT NULL AND outcome IS NULL"
        )
        for repair_id, raw in rows:
            fix = read_fix(raw)
            after = self._rows(
                """
                SELECT t.from_account, t.to_account, s.is_alert
                FROM ops.scores s JOIN raw.transactions t ON t.event_id = s.event_id
                WHERE s.release_id = %s AND s.older_is_alert IS NULL AND s.revision = 1
                  AND NOT s.is_shadow
                  AND s.scored_at >= (
                    SELECT applied_at FROM ops.repairs WHERE repair_id = %s::uuid
                  )
                ORDER BY s.scored_at LIMIT %s
                """,
                (fix.release_id, repair_id, RECOVERY_PAYMENTS),
            )
            alerts = _pairs([r[:2] for r in after if r[2]])
            worked = recovered(len(after), alerts, NORMAL_ALERT_RATE)
            if worked is None:
                continue
            corrected = self._correct_scores(fix) if worked else 0
            outcome = "recovered" if worked else "not_recovered"
            self._do(
                "UPDATE ops.repairs SET outcome = %s, finished_at = now(), corrected = %s "
                "WHERE repair_id = %s::uuid",
                (outcome, corrected, repair_id),
            )
            numbers = {
                "payments": len(after),
                "alerts": len(alerts),
                "false_alerts": alerts_outside_groups(alerts),
                "scores_corrected": corrected,
            }
            append_seal(
                self.conn,
                self.keys,
                f"outcome/{fix.fingerprint}",
                {
                    "kind": "outcome",
                    "fix_fingerprint": fix.fingerprint,
                    "outcome": outcome,
                    "numbers": numbers,
                },
            )
            self.logger.log(
                "INFO" if worked else "ERROR", outcome, "Checked the rollback", **numbers
            )
        self.conn.commit()

    def _correct_scores(self, fix: Fix) -> int:
        """Add the older version's answer as the newest revision. The wrong one stays stored."""
        return self._do(
            """
            INSERT INTO ops.scores (
              event_id, revision, event_time, score, is_alert, model_version, is_shadow, release_id
            )
            SELECT event_id, revision + 1, event_time, older_score, older_is_alert,
                   older_version, false, release_id
            FROM ops.scores
            WHERE release_id = %s AND model_version = %s AND revision = 1 AND NOT is_shadow
              AND older_is_alert IS NOT NULL
            ON CONFLICT (event_id, revision, model_version) DO NOTHING
            """,
            (fix.release_id, fix.bad.model),
        )
