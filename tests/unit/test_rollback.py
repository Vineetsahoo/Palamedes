"""The exact fix, the live check, and who may make the scorer go back."""

from __future__ import annotations

from typing import Any

import pytest

from palamedes.model import CanaryConfig
from palamedes.rollback import (
    Fix,
    Scored,
    Version,
    alerts_outside_groups,
    live_check,
    read_fix,
    recovered,
)
from services.scorer.handler import OlderVersion, ScorerProcessor

GOOD, BAD = Version("m1", 0.14), Version("m1", 0.001)
FIX = Fix("inc-1", "r2", bad=BAD, good=GOOD)
GROUP = tuple(("hub", f"x{i}") for i in range(10))
LOOSE = tuple((f"a{i}", f"b{i}") for i in range(60))


def test_a_fix_survives_the_way_through_json_and_every_field_counts() -> None:
    assert read_fix(FIX.as_dict()) == FIX
    others = (
        Fix("inc-2", "r2", BAD, GOOD),
        Fix("inc-1", "r3", BAD, GOOD),
        Fix("inc-1", "r2", GOOD, BAD),
        Fix("inc-1", "r2", BAD, Version("m1", 0.15)),
    )
    assert len({f.fingerprint for f in (FIX, *others)}) == 5


@pytest.mark.parametrize(
    "change",
    [
        {"extra": 1},
        {"release_id": ""},
        {"release_id": None},
        {"bad": {"model": "m1"}},
        {"good": {"model": "", "alert_limit": 0.1}},
        {"good": {"model": "m1", "alert_limit": 0}},
        {"good": {"model": "m1", "alert_limit": 1}},
        {"good": {"model": "m1", "alert_limit": True}},
        {"good": {"model": "m1", "alert_limit": float("nan")}},
        {"good": "m1"},
    ],
)
def test_an_odd_fix_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        read_fix({**FIX.as_dict(), **change})
    with pytest.raises(ValueError):
        read_fix(None)


def _scored(also: tuple[bool, ...], older: tuple[tuple[str, str], ...], missing: int = 0) -> Scored:
    return Scored(1000, missing, GROUP + LOOSE, also, older)


def test_going_back_is_good_when_the_noise_goes_and_the_group_stays() -> None:
    checks = live_check(_scored((True,) * 10 + (False,) * 60, GROUP), 0.012)
    assert checks == {"problem_is_gone": True, "attack_still_found": True, "no_data_lost": True}


def test_going_back_is_refused_when_it_would_silence_a_linked_group() -> None:
    checks = live_check(_scored((True,) * 7 + (False,) * 63, GROUP[:7]), 0.012)
    assert not checks["attack_still_found"]


def test_going_back_is_refused_when_the_older_version_is_as_noisy_or_was_not_measured() -> None:
    noisy = live_check(_scored((True,) * 70, GROUP + LOOSE), 0.012)
    assert not noisy["problem_is_gone"]
    unmeasured = live_check(_scored((True,) * 10 + (False,) * 60, GROUP, missing=1), 0.012)
    assert not unmeasured["no_data_lost"]
    nothing = live_check(Scored(0, 0, (), (), ()), 0.012)
    assert not nothing["problem_is_gone"] and not nothing["no_data_lost"]


def test_recovery_needs_500_payments_and_ignores_a_running_attack() -> None:
    assert recovered(499, [], 0.012) is None
    assert recovered(500, GROUP * 3, 0.012) is True
    assert recovered(500, LOOSE, 0.012) is False
    assert alerts_outside_groups(GROUP + LOOSE) == 60


# ---- the scorer decides for itself ----------------------------------------------------------


class _Model:
    metadata = type("Meta", (), {"model_version": "m1", "alert_limit": 0.14})()

    def predict_proba_one(self, _values: object) -> float:
        return 0.05


@pytest.fixture(scope="module")
def people() -> list[Any]:
    pytest.importorskip(
        "cryptography.hazmat.primitives.asymmetric.mldsa", exc_type=ImportError, reason="sign"
    )
    from palamedes.seal import new_keys

    return [new_keys(), new_keys(), new_keys()]  # two known people and a stranger


def _scorer(people: list[Any]) -> ScorerProcessor:
    model: Any = _Model()
    return ScorerProcessor(
        model,
        CanaryConfig("m1", None, None, 0),
        alert_limit_override=0.001,
        older=OlderVersion(model, 0.14),
        release_id="r2",
        people=[p.public for p in people[:2]],
    )


def _order(fix: Fix, signers: list[Any]) -> dict[str, Any]:
    from palamedes.seal import approve

    return {"fix": fix.as_dict(), "approvals": [approve(fix.fingerprint, k) for k in signers]}


def test_two_known_people_make_the_scorer_go_back_once(people: list[Any]) -> None:
    scorer = _scorer(people)
    order = _order(FIX, people[:2])
    assert scorer.roll_back(order) == (True, FIX.fingerprint)
    assert scorer.live_version == GOOD and scorer.older_version is None
    assert scorer.roll_back(order)[0] is False  # sent twice changes nothing
    assert scorer.live_version == GOOD


@pytest.mark.parametrize("who", [[], [0], [0, 0], [0, 2], [2, 2]])
def test_fewer_than_two_known_people_change_nothing(who: list[int], people: list[Any]) -> None:
    scorer = _scorer(people)
    assert scorer.roll_back(_order(FIX, [people[i] for i in who]))[0] is False
    assert scorer.live_version == BAD


def test_signatures_for_another_fix_or_a_changed_order_change_nothing(people: list[Any]) -> None:
    scorer = _scorer(people)
    other_release = Fix("inc-1", "r1", BAD, GOOD)
    other_target = Fix("inc-1", "r2", BAD, Version("m1", 0.99))
    for fix in (other_release, other_target):  # even signed by both people
        assert scorer.roll_back(_order(fix, people[:2]))[0] is False
    reused = {**_order(Fix("inc-9", "r2", BAD, GOOD), people[:2]), "fix": FIX.as_dict()}
    missing = _order(FIX, people[:2])
    for approval in missing["approvals"]:
        del approval["signatures"]["slh-dsa-sha2-192f"]
    odd: list[dict[str, Any]] = [
        reused,
        missing,
        {},
        {"fix": FIX.as_dict()},
        {"fix": FIX.as_dict(), "approvals": "yes"},
        {"fix": FIX.as_dict(), "approvals": ["yes"]},
        {"unparseable_message": "x"},
    ]
    for message in odd:
        assert scorer.roll_back(message)[0] is False
    assert scorer.live_version == BAD
