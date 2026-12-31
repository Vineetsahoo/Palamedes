"""The extra tests after the final result, on small made-up payments."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from evaluation import extra
from evaluation.network import History, Hour, Row
from evaluation.stress import answers, busy_alerts, split_attack, stress_hour, summarise
from palamedes.concentration import linked_alerts

START = datetime(2022, 9, 9, 10, tzinfo=UTC)
CALM = [(f"x{i}", f"y{i}") for i in range(500)]


def attack_of(n: int) -> list[Row]:
    return [
        Row(i, START, "1", "hub", "2", f"m{i}", 1.0, "Euro", 1.0, "Euro", "ACH") for i in range(n)
    ]


def test_busy_alerts_share_one_account_and_skip_real_alerts() -> None:
    pairs = [("shop", f"c{i}") for i in range(30)] + CALM[:50]
    already = np.zeros(80, dtype=bool)
    already[:5] = True
    masks = busy_alerts(pairs, already, 10, np.random.default_rng(1))
    assert len(masks) == 1  # only the shop has ten payments
    assert masks[0].sum() == 10
    assert not (masks[0] & already).any()
    assert linked_alerts([p for p, yes in zip(pairs, masks[0], strict=True) if yes]) == 10


@pytest.mark.parametrize(("group", "largest"), [(0, 12), (5, 5), (3, 3), (1, 1)])
def test_a_split_attack_shares_accounts_only_inside_its_groups(group: int, largest: int) -> None:
    moved = split_attack(attack_of(12), group)
    assert len(moved) == 12
    assert linked_alerts([(r.from_account, r.to_account) for r in moved]) == largest


def test_the_answers_use_the_main_rules() -> None:
    history = History(CALM, seed=1)
    names = [("hub", f"m{i}") for i in range(6)] + CALM[:40]
    everything = np.ones(46, dtype=bool)
    said = answers(names, everything, np.arange(46) < 6, history)
    assert said["says_linked"] and said["says_twice_linked"]
    few = answers(names, everything, np.arange(46) < 4, history)
    assert not few["says_twice_linked"]  # four alerts are too few to tell


def test_one_stress_hour_and_its_summary() -> None:
    pairs = [("shop", f"c{i}") for i in range(30)] + CALM[:70]
    scores = np.linspace(0.0, 0.7, 100)
    hour = Hour(
        START, 7, 0.8, pairs, scores, History(CALM, seed=1), [(1, "FAN-OUT", attack_of(12))],
        lambda attack: np.concatenate([scores, np.full(len(attack), 0.9)]),
        lambda extra: float(scores[-extra]),
    )  # fmt: skip
    import pandas as pd

    summary = summarise(pd.DataFrame(stress_hour(hour))).set_index(["case", "level", "method"])
    assert summary.loc[("evade", 0, "twice_linked"), "warned"] == 1.0
    assert summary.loc[("evade", 1, "twice_linked"), "warned"] == 0.0
    assert summary.loc[("busy_both", 10, "twice_linked"), "warned"] == 1.0
    assert summary.loc[("busy_new_only", 10, "twice_linked"), "warned"] == 0.0
    assert summary.loc[("busy_new_only", 10, "linked"), "warned"] == 1.0


def test_the_final_seed_is_never_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["extra", "seed", "--seed", "7"])
    with pytest.raises(SystemExit, match="ran once"):
        extra.main()
