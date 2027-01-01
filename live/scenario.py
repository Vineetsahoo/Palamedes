"""One live situation from start to end, on any system that offers the few actions below.

The same steps run in the unit tests (services as threads, PostgreSQL real, Kafka replaced) and on
GitHub (real containers). The rules are in docs/superpowers/specs/2027-01-01-live-repair-design.md.
"""

from __future__ import annotations

import itertools
import json
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from injector.attacks import generate_attack_events
from injector.core import make_normal_event
from palamedes.rollback import read_fix
from palamedes.seal import Keys, approve, check_chain, load_public, new_keys

GOOD_LIMIT = 0.14  # the limit that training chose for this model
BAD_LIMIT = 0.001  # almost everything unusual becomes an alert
HARMLESS_LIMIT = 0.13
CALM_PAYMENTS = 4000
MAX_PAYMENTS = 12_000
ATTACK_MINUTES = 190  # of simulated time, with 90 payments, so about one payment in twenty
SECONDS_APART = 6
START = datetime(2022, 9, 6, 8, tzinfo=UTC)

SITUATIONS: dict[str, dict[str, Any]] = {
    "bad_release_during_attack": {"limit": BAD_LIMIT, "attack": True},
    "bad_release": {"limit": BAD_LIMIT, "attack": False},
    "attack": {"limit": None, "attack": True},
    "harmless_release_during_attack": {"limit": HARMLESS_LIMIT, "attack": True},
    "calm": {"limit": None, "attack": False},
}


class System(Protocol):
    """What a situation needs from the system under test."""

    people_dir: Path  # public keys of the people who may approve
    seal_public: Path

    def start(self, settings: dict[str, Any]) -> None: ...
    def release(self, settings: dict[str, Any]) -> None: ...
    def send(self, payments: list[dict[str, object]]) -> None: ...
    def rows(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]: ...
    def write(self, sql: str, params: tuple[object, ...] = ()) -> None: ...


def scoring_settings(release_id: str, limit: float, older: float | None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "active_model_version": "xgb-hi-small-v1.0",
        "release_id": release_id,
        "previous_model_version": "xgb-hi-small-v1.0" if older is not None else None,
        "previous_alert_limit": older,
        "shadow_model_version": None,
        "canary_model_version": None,
        "canary_pct": 0,
        "alert_limit": limit,
    }


def payments(
    seed: int, attack: bool
) -> tuple[list[dict[str, object]], Iterator[dict[str, object]]]:
    """Calm payments first, then an endless stream that may hold one attack."""
    rng = np.random.default_rng(seed)
    times = (START + timedelta(seconds=SECONDS_APART * i) for i in itertools.count())
    calm = [make_normal_event(rng, next(times)) for _ in range(CALM_PAYMENTS)]

    def _rest() -> Iterator[dict[str, object]]:
        hidden: list[dict[str, object]] = []
        if attack:
            begin = START + timedelta(seconds=SECONDS_APART * CALM_PAYMENTS)
            variant = ("A1", "A2", "A4")[seed % 3]
            hidden, _, _ = generate_attack_events(variant, "easy", rng, begin, ATTACK_MINUTES)
        for when in times:
            ordinary = make_normal_event(rng, when)
            while hidden and str(hidden[0]["event_time"]) <= str(ordinary["event_time"]):
                yield hidden.pop(0)
            yield ordinary

    return calm, _rest()


@dataclass
class Result:
    situation: str
    seed: int
    verdicts: list[str] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "situation": self.situation,
            "seed": self.seed,
            "passed": self.passed,
            "verdicts": self.verdicts,
            "checks": self.checks,
            "numbers": self.numbers,
        }


class _Stream(threading.Thread):
    """Keeps payments flowing at a steady rate while people and services do their work."""

    def __init__(self, system: System, source: Iterator[dict[str, object]], rate: float) -> None:
        super().__init__(daemon=True)
        self.system, self.source, self.rate = system, source, rate
        self.sent = 0
        self.stop = threading.Event()

    def run(self) -> None:
        batch = max(1, int(self.rate / 5))
        while not self.stop.is_set() and self.sent < MAX_PAYMENTS:
            self.system.send(list(itertools.islice(self.source, batch)))
            self.sent += batch
            time.sleep(batch / self.rate)


class Situation:
    """Runs one situation and collects what happened."""

    def __init__(self, system: System, name: str, seed: int, rate: float = 100.0) -> None:
        self.system = system
        self.plan = SITUATIONS[name]
        self.result = Result(name, seed)
        self.rate = rate
        self.people = [new_keys(), new_keys()]
        self.stranger = new_keys()
        self.at_the_end: list[str] = []
        for i, person in enumerate(self.people):
            person.public.save(system.people_dir / f"person-{i + 1}.json")

    # ---- waiting ----

    def _one(self, sql: str, params: tuple[object, ...] = ()) -> Any:
        rows = self.system.rows(sql, params)
        return rows[0][0] if rows else None

    def _wait(self, sql: str, seconds: float, params: tuple[object, ...] = ()) -> Any:
        """Ask until the first column is neither NULL nor false. None when time is up."""
        give_up_at = time.monotonic() + seconds
        while time.monotonic() < give_up_at:
            value = self._one(sql, params)
            if value:
                return value
            time.sleep(0.2)
        return None

    def _note_verdicts(self) -> None:
        """Every verdict that was ever reported, in order, from the sealed records.

        The incident itself keeps only the newest one, and that changes when a repair works.
        """
        rows = self.system.rows(
            "SELECT DISTINCT ON (s.record->'body'->>'verdict', s.record->'body'->>'incident_id') "
            "s.seq, s.record->'body'->>'verdict' FROM ops.seals s "
            "WHERE s.record->'body'->>'kind' = 'incident' "
            "ORDER BY s.record->'body'->>'verdict', s.record->'body'->>'incident_id', s.seq"
        )
        self.result.verdicts = [str(r[1]) for r in sorted(rows)]
        self.at_the_end = [
            str(r[0])
            for r in self.system.rows("SELECT verdict FROM ops.incidents WHERE closed_at IS NULL")
        ]

    # ---- steps ----

    def run(self) -> Result:
        calm, rest = payments(self.result.seed, bool(self.plan["attack"]))
        self.system.start(scoring_settings("r1", GOOD_LIMIT, None))
        for at in range(0, len(calm), 50):
            self.system.send(calm[at : at + 50])
            time.sleep(50 / self.rate)
        stored = self._wait("SELECT count(*) >= %s FROM ops.scores", 120, (len(calm),))
        self.result.checks["calm_payments_stored"] = bool(stored)
        self.result.numbers["calm_payments_stored"] = int(
            self._one("SELECT count(*) FROM ops.scores") or 0
        )
        before = int(self._one("SELECT count(*) FROM ops.incidents") or 0)
        self.result.numbers["incidents_in_the_calm_part"] = before

        limit = self.plan["limit"]
        if limit is not None:
            self.system.release(scoring_settings("r2", float(limit), GOOD_LIMIT))
        stream = _Stream(self.system, rest, self.rate)
        stream.start()
        try:
            if limit == BAD_LIMIT:
                self._repair()
            else:
                self._watch_only(stream)
        finally:
            stream.stop.set()
            stream.join()
        # The repair service seals once a second, so give it time for the last verdict.
        time.sleep(3)
        self._note_verdicts()
        self._judge()
        self._check_seals()
        return self.result

    def _watch_only(self, stream: _Stream) -> None:
        """Nothing may be rolled back here, so let enough payments pass to be sure."""
        while stream.sent < 3000:
            time.sleep(0.5)
        # Everything that was sent has to be judged before the verdict counts.
        self._wait(
            "SELECT count(*) >= %s FROM ops.scores", 120, (CALM_PAYMENTS + stream.sent - 200,)
        )
        time.sleep(3)

    def _sign(self, fingerprint: str, keys: Keys) -> None:
        self.system.write(
            "INSERT INTO ops.approvals (fix_fingerprint, signed_by, approval) "
            "VALUES (%s, %s, %s::json)",
            (fingerprint, keys.public.name, json.dumps(approve(fingerprint, keys))),
        )

    def _repair(self) -> None:
        numbers, checks = self.result.numbers, self.result.checks
        ready = self._wait(
            "SELECT fix_fingerprint FROM ops.repairs WHERE gate_passed AND fix IS NOT NULL", 90
        )
        checks["rollback_proposed_and_checked"] = ready is not None
        if ready is None:
            return
        ((raw, report),) = self.system.rows(
            "SELECT fix, gate_report FROM ops.repairs WHERE fix_fingerprint = %s", (ready,)
        )
        checks["the_fix_is_exact"] = read_fix(raw).fingerprint == ready
        numbers["live_check"] = report["numbers"]

        # One signature, then one person twice and a stranger. None of it may be enough.
        self._sign(ready, self.people[0])
        self._sign(ready, self.stranger)
        time.sleep(6)
        applied = "SELECT applied_at IS NOT NULL FROM ops.repairs WHERE fix_fingerprint = %s"
        checks["no_rollback_without_two_known_people"] = not self._one(applied, (ready,))

        self._sign(ready, self.people[1])
        signed_at = self._one("SELECT clock_timestamp()")
        checks["rolled_back"] = bool(self._wait(applied, 60, (ready,)))
        outcome = self._wait(
            "SELECT outcome FROM ops.repairs WHERE fix_fingerprint = %s", 120, (ready,)
        )
        checks["recovered"] = outcome == "recovered"
        self._time(signed_at, ready)

    def _time(self, signed_at: datetime, fingerprint: str) -> None:
        """Seconds between the steps, all from the clock of the database."""
        rows = self.system.rows(
            """
            SELECT (SELECT min(scored_at) FROM ops.scores WHERE older_is_alert IS NOT NULL),
                   (SELECT min(scored_at) FROM ops.scores
                    WHERE release_id = 'r2' AND older_is_alert IS NULL AND revision = 1),
                   r.applied_at, r.finished_at, r.corrected, r.proposed_at,
                   (SELECT count(*) FROM ops.scores WHERE older_is_alert IS NOT NULL),
                   (SELECT min(s.sealed_at) FROM ops.seals s WHERE s.subject LIKE 'incident/%%bad_release%%')
            FROM ops.repairs r WHERE r.fix_fingerprint = %s
            """,
            (fingerprint,),
        )
        first_bad, first_good, _, finished, corrected, proposed, judged, verdict_at = rows[0]
        numbers = self.result.numbers

        def _seconds(start: Any, end: Any) -> float | None:
            return round((end - start).total_seconds(), 1) if start and end else None

        numbers["seconds_from_bad_release_to_verdict"] = _seconds(first_bad, verdict_at)
        numbers["seconds_from_bad_release_to_proposed_rollback"] = _seconds(first_bad, proposed)
        numbers["seconds_from_second_signature_to_first_good_score"] = _seconds(
            signed_at, first_good
        )
        numbers["seconds_from_second_signature_to_recovered"] = _seconds(signed_at, finished)
        numbers["payments_scored_by_the_bad_release"] = int(judged)
        numbers["scores_corrected"] = corrected
        self.result.checks["every_wrong_score_corrected"] = corrected == judged
        wrong = int(
            self._one(
                "SELECT count(*) FROM (SELECT DISTINCT ON (event_id) event_id, is_alert, "
                "model_version, release_id, older_is_alert FROM ops.scores "
                "ORDER BY event_id, revision DESC) s WHERE older_is_alert IS NOT NULL"
            )
            or 0
        )
        self.result.checks["newest_scores_come_from_the_good_version"] = wrong == 0

    def _judge(self) -> None:
        """Compare with the rules that were saved before the test."""
        verdicts, checks = self.result.verdicts, self.result.checks
        name = self.result.situation
        repaired = bool(self._one("SELECT count(*) FROM ops.repairs WHERE applied_at IS NOT NULL"))
        if name == "bad_release_during_attack":
            checks["verdict"] = "bad_release_and_possible_attack" in verdicts
            checks["attack_still_open_at_the_end"] = any("attack" in v for v in self.at_the_end)
        elif name == "bad_release":
            checks["verdict"] = "bad_release" in verdicts
            checks["no_attack_reported"] = not any("attack" in v for v in verdicts)
        elif name == "calm":
            checks["verdict"] = all(v == "undetermined" for v in verdicts)
        else:
            checks["verdict"] = "attack" in verdicts
            checks["release_not_blamed"] = not any("bad_release" in v for v in verdicts)
        if self.plan["limit"] != BAD_LIMIT:
            checks["no_rollback"] = not repaired

    def _chain(self) -> list[dict[str, Any]]:
        return [dict(r[0]) for r in self.system.rows("SELECT record FROM ops.seals ORDER BY seq")]

    def _check_seals(self) -> None:
        public = load_public(self.system.seal_public)
        chain = self._chain()
        self.result.numbers["sealed_records"] = len(chain)
        self.result.checks["sealed_records_are_intact"] = check_chain(chain, public) == []
        if self.result.situation != "bad_release_during_attack" or not chain:
            return
        # Someone with full rights over the database rewrites one verdict.
        self.system.write(
            "ALTER TABLE ops.seals DISABLE TRIGGER USER; "
            "UPDATE ops.seals SET record = replace(record::text, 'possible_attack', 'all_clear')::json "
            "WHERE subject LIKE 'incident/%'; ALTER TABLE ops.seals ENABLE TRIGGER USER"
        )
        self.result.checks["a_changed_record_is_noticed"] = check_chain(self._chain(), public) != []
