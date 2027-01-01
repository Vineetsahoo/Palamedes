"""Rules that only matter with the small numbers of a live window (version 5)."""

from __future__ import annotations

from dataclasses import MISSING, fields
from datetime import UTC, datetime
from typing import Any

import pytest

from palamedes.decide import decide
from palamedes.evidence import release_growth, share_removed
from palamedes.schema import EvidenceRecord

NOW = datetime(2027, 1, 1, tzinfo=UTC)


def _verdict(**signals: Any) -> str:
    required = {
        f.name: None
        for f in fields(EvidenceRecord)
        if f.default is MISSING and f.name != "unavailable"
    }
    given = {"schema_version": 1, "window_start": NOW, "window_end": NOW, **signals}
    return decide(EvidenceRecord(**{**required, **given}))[0]


FEW = {"alert_rate_ratio": 2.8, "top_account_share": 1.0}


def test_a_few_unrelated_alerts_are_not_an_attack() -> None:
    assert "attack" in _verdict(**FEW)  # nobody looked for links
    assert "attack" not in _verdict(**FEW, linked_count=1)
    assert "attack" not in _verdict(**FEW, linked_count=6, linked_share=0.1, linked_chance=0.3)


def test_linked_alerts_are_still_an_attack() -> None:
    assert "attack" in _verdict(**FEW, linked_count=6)  # too little history to compare with
    assert "attack" in _verdict(**FEW, linked_count=6, linked_share=0.8, linked_chance=0.3)


def test_growth_confirms_a_bad_release_even_when_the_attack_keeps_its_alerts() -> None:
    shared = {
        "release_recent": 1,
        "alert_rate_ratio": 8.0,
        "alerts_removed": 0.7,
        "alerts_left": 12,
        "share_left": 0.9,
        "share_left_chance": 0.3,
    }
    assert _verdict(**shared, release_growth=5.0) == "bad_release_and_possible_attack"
    assert "bad_release" not in _verdict(**shared, release_growth=1.0)


@pytest.mark.parametrize(
    ("now", "older", "kept", "growth"),
    [(0, 0, 0, 1.0), (5, 5, 5, 1.0), (6, 2, 2, 1.0), (30, 3, 3, 10.0), (30, 0, 0, 30.0)],
)
def test_growth_needs_five_alerts_of_its_own(
    now: int, older: int, kept: int, growth: float
) -> None:
    assert release_growth(now, older, kept) == growth


def test_share_removed_survives_zero() -> None:
    assert share_removed(0, 0, 0.0) == 0.0
    assert share_removed(30, 3, 3.0) == 1.0
