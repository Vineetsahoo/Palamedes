"""The exact fix for a bad release, and the live check on the payments it scored (version 5).

A fix names one release and two versions. People sign its fingerprint, so an approval is good for
this fix only. Nothing here reads, writes or sends.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from palamedes.concentration import MIN_ALERTS, AlertAccounts, linked_groups
from palamedes.seal import canonical

FALSE_ALERT_FACTOR = 2.0  # the same factor that opens an incident
RECOVERY_PAYMENTS = 500
GROUP_KEPT = 0.8  # of a linked group that the older version must raise as well


@dataclass(frozen=True)
class Version:
    """A fraud model and the score above which it raises an alert."""

    model: str
    alert_limit: float

    def __str__(self) -> str:
        return f"{self.model} with alert limit {self.alert_limit:g}"


@dataclass(frozen=True)
class Fix:
    """Go back from one version to the one before it, for one release."""

    incident_id: str
    release_id: str
    bad: Version
    good: Version

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(canonical(self.as_dict())).hexdigest()

    def __str__(self) -> str:
        return f"Release {self.release_id}: go back from {self.bad} to {self.good}"


def _version(raw: object) -> Version:
    if not isinstance(raw, Mapping) or set(raw) != {"model", "alert_limit"}:
        raise ValueError("A version needs a model and an alert limit")
    limit = raw.get("alert_limit")
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not 0 < limit < 1:
        raise ValueError("An alert limit lies between 0 and 1")
    model = raw.get("model")
    if not isinstance(model, str) or not model:
        raise ValueError("A version needs the name of a model")
    return Version(model, float(limit))


def read_fix(raw: object) -> Fix:
    """Read a fix that came from outside. Raises ValueError when anything is missing or odd."""
    if not isinstance(raw, Mapping) or set(raw) != {"incident_id", "release_id", "bad", "good"}:
        raise ValueError("A fix holds an incident, a release and two versions")
    incident_id, release_id = raw["incident_id"], raw["release_id"]
    if not isinstance(incident_id, str) or not isinstance(release_id, str) or not release_id:
        raise ValueError("A fix needs the names of an incident and a release")
    return Fix(incident_id, release_id, _version(raw["bad"]), _version(raw["good"]))


@dataclass(frozen=True)
class Scored:
    """The stored scores of one group of payments."""

    payments: int
    older_missing: int  # payments that the older version did not judge
    alerts: tuple[AlertAccounts, ...]  # raised by the version that was live
    also_older: tuple[bool, ...]  # for each of those: does the older version raise it as well?
    older_alerts: tuple[AlertAccounts, ...]  # everything that the older version raises

    @property
    def kept(self) -> tuple[AlertAccounts, ...]:
        return tuple(a for a, both in zip(self.alerts, self.also_older, strict=True) if both)


def false_alerts_allowed(payments: int, normal_rate: float) -> float:
    """How many alerts outside linked groups still count as ordinary."""
    return max(float(MIN_ALERTS), FALSE_ALERT_FACTOR * payments * normal_rate)


def alerts_outside_groups(alerts: Sequence[AlertAccounts]) -> int:
    """Alerts that are not part of any linked group worth checking."""
    return len(alerts) - sum(len(group) for group in linked_groups(alerts))


def _groups_stay(scored: Scored) -> bool:
    """A linked group may be an attack, so going back must not silence any of them."""
    return all(
        sum(scored.also_older[i] for i in group) >= GROUP_KEPT * len(group)
        for group in linked_groups(scored.alerts)
    )


def live_check(scored: Scored, normal_rate: float) -> dict[str, bool]:
    """Would the older version have been better on exactly these payments?"""
    allowed = false_alerts_allowed(scored.payments, normal_rate)
    own = len(scored.alerts) - len(scored.kept)
    return {
        "problem_is_gone": scored.payments > 0
        and own >= MIN_ALERTS
        and alerts_outside_groups(scored.older_alerts) <= allowed,
        "attack_still_found": _groups_stay(scored),
        "no_data_lost": scored.payments > 0 and scored.older_missing == 0,
    }


def recovered(payments: int, alerts: Sequence[AlertAccounts], normal_rate: float) -> bool | None:
    """After the rollback: are false alerts back to normal? None means too early to tell."""
    if payments < RECOVERY_PAYMENTS:
        return None
    return alerts_outside_groups(alerts) <= false_alerts_allowed(payments, normal_rate)
