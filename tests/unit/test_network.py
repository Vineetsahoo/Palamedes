"""The whole-network experiment, on small made-up payments. No result from here is reported."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from evaluation.ibm_data import Pattern
from evaluation.network import (
    History,
    Row,
    features_with_attack,
    hour_features,
    rows_of,
    squeeze_rows,
)
from palamedes.concentration import linked_alerts
from palamedes.schema import TransactionEvent
from tests.unit.test_hidden_attack import pay

START = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)


def test_linked_alerts_finds_hubs_and_chains() -> None:
    hub = [("h", f"m{i}") for i in range(6)]
    chain = [(f"c{i}", f"c{i + 1}") for i in range(7)]
    lone = [(f"x{i}", f"y{i}") for i in range(20)]
    assert linked_alerts(hub + lone) == 6
    assert linked_alerts(chain + hub + lone) == 7
    assert linked_alerts([]) == 0
    assert linked_alerts([("a", "a")]) == 1


def random_rows(n: int, accounts: int, seed: int = 3) -> list[Row]:
    rng = np.random.default_rng(seed)
    seconds = np.sort(rng.uniform(-6 * 3600, 3599, n))
    return [
        Row(
            i, START + timedelta(seconds=float(s)), "1", f"a{rng.integers(accounts)}", "2",
            f"a{rng.integers(accounts)}", float(rng.lognormal(5, 1)), "Euro",
            float(rng.lognormal(5, 1)), "Euro", "ACH",
        )
        for i, s in enumerate(seconds)
    ]  # fmt: skip


def test_the_short_way_gives_the_same_features_as_the_full_way() -> None:
    """Only payments that share an account with the attack can change."""
    rows = random_rows(4000, accounts=60)
    payments: tuple[TransactionEvent, ...] = tuple(
        pay(i, START + timedelta(hours=i), "a1" if i % 2 else "new", f"a{i}", "500")
        for i in range(8)
    )
    attack = squeeze_rows(Pattern(0, "FAN-OUT", payments), START, first_id=10**9)
    base = hour_features(rows, START)
    short = features_with_attack(rows, base, attack, START)
    full = hour_features(sorted([*rows, *attack], key=lambda r: r.event_time), START)
    assert short.keys() == full.keys()
    for key, values in full.items():
        np.testing.assert_allclose(short[key], values)
    assert any(not np.allclose(base[k], short[k]) for k in base)  # the attack did change some


def test_history_gives_chance_in_two_ways() -> None:
    lone = [(f"x{i}", f"y{i}") for i in range(300)]
    burst = [("h", f"m{i}") for i in range(30)]
    history = History(lone + burst + lone, seed=1)
    assert history.chance([("h", f"q{i}") for i in range(10)])["linked_block"] < 0.1
    assert history.chance(lone[:10])["linked_block"] > 0.9
    scattered = history.chance(burst[:10])
    assert scattered["linked_random"] < scattered["linked_block"]  # bursts do happen in calm hours
    assert history.chance([])["linked_block"] == 1.0


def test_rows_leave_the_label_behind() -> None:
    frame = pd.DataFrame(
        {
            "event_time": [pd.Timestamp(START)], "from_bank": ["1"], "from_account": ["1:a"],
            "to_bank": ["2"], "to_account": ["2:b"], "amount_received": ["1.5"],
            "receiving_currency": ["Euro"], "amount_paid": ["1.5"], "pay_currency": ["Euro"],
            "pay_format": ["ACH"], "label": [1],
        }
    )  # fmt: skip
    row = rows_of(frame)[0]
    assert not hasattr(row, "label")
    assert row.amount_paid == 1.5
