"""The hidden-attack experiment, on a small made-up world. No result from here is reported."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import numpy as np
import pandas as pd
import pytest

from evaluation.hidden_attack import (
    LAST_DAY_END,
    LEVELS,
    METHODS,
    final_run_allowed,
    load_banks,
    loose_limit,
    mapped_limit,
    pick_patterns,
    quiet_hours,
    run_split,
    squeeze,
    summarise,
    tune_lower_limit,
    wilson,
    without_originals,
)
from evaluation.ibm_data import Pattern
from palamedes.schema import TransactionEvent

HOUR = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)


def pay(number: int, when: datetime, sender: str, receiver: str, amount: str) -> TransactionEvent:
    return TransactionEvent(
        UUID(int=number), 1, when, "1", sender, "2", receiver,
        Decimal(amount), "Euro", Decimal(amount), "Euro", "ACH",
    )  # fmt: skip


def test_squeezing_keeps_order_amounts_and_accounts() -> None:
    slow = Pattern(
        0,
        "FAN-OUT",
        tuple(pay(i, HOUR + timedelta(days=i), "hub", f"m{i}", f"{100 + i}") for i in range(8)),
    )
    fast = squeeze(slow, HOUR)
    assert [e.to_account for e in fast] == [f"m{i}" for i in range(8)]
    assert [e.amount_paid for e in fast] == [e.amount_paid for e in slow.payments]
    assert fast[0].event_time == HOUR
    assert fast[-1].event_time < HOUR + timedelta(hours=1)
    same_minute = Pattern(1, "FAN-IN", tuple(pay(i, HOUR, "a", "b", "1") for i in range(3)))
    assert len({e.event_time for e in squeeze(same_minute, HOUR)}) == 3


def test_loose_limit_adds_the_asked_number_of_false_alerts() -> None:
    normal = np.linspace(0.0, 0.5, 101)
    limit = loose_limit(normal, good_limit=0.6, extra=10)
    assert int((normal >= limit).sum()) == 10
    assert loose_limit(normal, good_limit=0.6, extra=0) == 0.6
    assert loose_limit(normal, good_limit=0.6, extra=10_000) is None


def test_score_mapping_keeps_the_usual_number_of_alerts() -> None:
    new_model = np.linspace(0.0, 1.0, 1001)
    assert int((new_model >= mapped_limit(new_model, 0.01)).sum()) == 10
    tied = np.array([0.9] * 50 + [0.95] * 5 + [0.1] * 945)
    assert int((tied >= mapped_limit(tied, 0.01)).sum()) == 5  # never more than asked for
    assert not (tied >= mapped_limit(tied, 0.0001)).any()


def test_score_mapping_undoes_a_loose_limit(world: tuple[pd.DataFrame, list[Pattern]]) -> None:
    frame, patterns = world
    table, _ = run_split({"b1": frame}, patterns, "practice", seed=3)
    loose = table[table["release"] == "loose_limit"]
    before = loose[loose["level"] == 0].set_index(["pattern_id", "has_attack"])["says_A"]
    for (pattern, attack), said in (
        loose[loose["level"] == 5].set_index(["pattern_id", "has_attack"])["says_G"].items()
    ):
        assert said == before[(pattern, attack)]
    assert (table["attack_alerts_mapped"] <= table["size"]).all()


def test_wilson_range() -> None:
    low, high = wilson(90, 100)
    assert (round(low, 3), round(high, 3)) == (0.826, 0.945)
    assert wilson(0, 0) == (0.0, 1.0)


def make_rows(method_hits: dict[str, bool], attack: bool, n: int) -> list[dict[str, object]]:
    return [
        {
            "release": "loose_limit", "level": 5, "has_attack": attack, "bank": "b",
            "enough_alerts": True, "share": 0.2 if attack else 0.05,
            **{f"says_{m}": method_hits.get(m, False) for m in METHODS},
        }
        for _ in range(n)
    ]  # fmt: skip


def test_the_lower_limit_is_tuned_to_keep_wrong_warnings_rare() -> None:
    frame = pd.DataFrame(make_rows({}, True, 20) + make_rows({}, False, 20))
    limit = tune_lower_limit(frame)
    assert 0.05 < limit <= 0.2


def test_summary_counts_hidden_attacks_and_wrong_warnings() -> None:
    frame = pd.DataFrame(make_rows({"E": True}, True, 9) + make_rows({"A": True}, False, 3))
    table = summarise(frame).set_index(["release", "level", "method"])
    assert table.loc[("loose_limit", 5, "E"), "still_reported"] == 1.0
    assert table.loc[("loose_limit", 5, "A"), "still_reported"] == 0.0
    assert table.loc[("loose_limit", 5, "A"), "wrong_warnings"] == 1.0


def test_the_final_run_happens_once_and_only_on_purpose(tmp_path: Path) -> None:
    settings, result = tmp_path / "settings.json", tmp_path / "final.csv"
    assert not final_run_allowed(settings, result, confirmed=True)[0]  # nothing tuned yet
    settings.write_text("{}", encoding="utf-8")
    assert not final_run_allowed(settings, result, confirmed=False)[0]
    assert final_run_allowed(settings, result, confirmed=True)[0]
    result.write_text("x", encoding="utf-8")
    assert not final_run_allowed(settings, result, confirmed=True)[0]


@pytest.fixture(scope="module")
def world() -> tuple[pd.DataFrame, list[Pattern]]:
    """Ten days at one bank. Laundering uses large round sums, so a model can learn it."""
    rng = np.random.default_rng(5)
    start = datetime(2022, 9, 1, tzinfo=UTC)
    rows: list[tuple[TransactionEvent, int]] = []
    n = 0
    for hour in range(240):
        for _ in range(60):
            n += 1
            when = start + timedelta(hours=hour, seconds=float(rng.uniform(0, 3599)))
            amount = f"{float(rng.lognormal(6, 1)):.2f}"
            who = rng.integers(0, 2000, 2)
            rows.append((pay(n, when, f"c{who[0]}", f"c{who[1]}", amount), 0))
    patterns: list[Pattern] = []
    for p in range(30):
        day = start + timedelta(hours=8 * p)
        members = []
        for i in range(12):
            n += 1
            ev = pay(n, day + timedelta(minutes=10 * i), f"hub{p}", f"m{p}-{i}", "90000.00")
            members.append(ev)
            rows.append((ev, 1))
        patterns.append(Pattern(p, "FAN-OUT", tuple(members)))
    rows.sort(key=lambda r: r[0].event_time)
    fields = (
        "event_time", "from_bank", "from_account", "to_bank", "to_account", "amount_received",
        "receiving_currency", "amount_paid", "pay_currency", "pay_format",
    )  # fmt: skip
    frame = pd.DataFrame([{f: getattr(ev, f) for f in fields} | {"label": y} for ev, y in rows])
    frame["amount_paid"] = frame["amount_paid"].astype(str)
    frame["amount_received"] = frame["amount_received"].astype(str)
    frame["event_time"] = pd.to_datetime(frame["event_time"], utc=True)
    return frame, patterns


def test_quiet_hours_hold_no_natural_attack_and_originals_are_removed(
    world: tuple[pd.DataFrame, list[Pattern]],
) -> None:
    frame, patterns = world
    bank = load_banks({"b1": frame})[0]
    hours = set(quiet_hours(bank, 1))
    assert hours
    for pattern in patterns:  # each one puts 6 laundering payments in its first hour
        assert pattern.payments[0].event_time.replace(minute=0) not in hours
    first = patterns[0]
    left = without_originals(bank.events, first)
    assert len(left) == len(bank.events) - len(first.payments)


def test_the_laundering_tail_never_enters_the_experiment(
    world: tuple[pd.DataFrame, list[Pattern]],
) -> None:
    """HI-Small ends with days that are mostly laundering (arXiv 2605.18913)."""
    frame, _ = world
    tail = frame.tail(500).copy()
    tail["event_time"] += pd.Timedelta(days=5)
    tail["label"] = 1
    banks = load_banks({"b1": pd.concat([frame, tail], ignore_index=True)})
    assert max(e.event_time for e in banks[0].events) < LAST_DAY_END
    assert len(banks[0].events) == int((frame["event_time"] < LAST_DAY_END).sum())


def test_a_pattern_belongs_to_the_days_where_it_starts() -> None:
    long = Pattern(
        0, "FAN-OUT", tuple(pay(i, HOUR + timedelta(days=i), "a", f"b{i}", "1") for i in range(8))
    )
    rng = np.random.default_rng(0)
    assert pick_patterns([long], HOUR, HOUR + timedelta(days=1), rng) == [long]
    assert pick_patterns([long], HOUR + timedelta(days=1), HOUR + timedelta(days=9), rng) == []


def test_the_whole_experiment_runs_and_repeats(
    world: tuple[pd.DataFrame, list[Pattern]],
) -> None:
    frame, patterns = world
    first, settings = run_split({"b1": frame}, patterns, "practice", seed=3)
    again, _ = run_split({"b1": frame}, patterns, "practice", seed=3)
    pd.testing.assert_frame_equal(first, again)
    assert set(first["level"]) <= set(LEVELS) | {-1}
    assert set(first["has_attack"]) == {True, False}
    assert {f"says_{m}" for m in METHODS} <= set(first.columns)
    assert 0.0 < settings["lower_limit"] <= 1.0
    # practice and test never share a pattern
    test, _ = run_split({"b1": frame}, patterns, "test", seed=3, settings=settings)
    assert not set(first["pattern_id"]) & set(test["pattern_id"])
