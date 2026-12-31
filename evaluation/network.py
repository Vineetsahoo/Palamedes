"""Does a bad release hide an attack in a whole payment network? (design section 12)

    python -m evaluation.network practice --rows      # print every measured hour
    python -m evaluation.network test --final         # once, by the owner

All of HI-Small is one network, as a company that serves many banks would see it. Labels train
the model, clean the background hours and mark the answers. They are never evidence.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from evaluation.hidden_attack import (
    HISTORY,
    HOUR,
    LAST_DAY_END,
    MIN_FOUND,
    damage,
    loose_limit,
    mapped_limit,
    squeeze,
)
from evaluation.ibm_data import Pattern, read_patterns, read_transactions
from palamedes.concentration import AlertAccounts, account_share, linked_alerts
from palamedes.features import FEATURE_NAMES, CausalFeatureExtractor
from palamedes.model import FraudModel, binary_f1_precision_recall, train_xgboost_model
from palamedes.schema import TransactionEvent

EXTRA = (0, 10, 25, 50, 100, 200, 400)  # false alerts that a loosened limit adds in the hour
REPEATS = 5  # each laundering pattern is tried in this many different hours
MIN_PATTERN = 6
DRAWS = 1000
Floats = NDArray[np.float64]


class Row(NamedTuple):
    """A payment with plain numbers. Five million full events would not fit in memory."""

    key: int
    event_time: datetime
    from_bank: str
    from_account: str
    to_bank: str
    to_account: str
    amount_paid: float
    pay_currency: str
    amount_received: float
    receiving_currency: str
    pay_format: str


def rows_of(frame: pd.DataFrame) -> list[Row]:
    """Turn table rows into payments. The label is left out on purpose."""
    return [
        Row(*values)
        for values in zip(
            frame.index.tolist(),
            frame["event_time"].dt.to_pydatetime(),
            frame["from_bank"].tolist(),
            frame["from_account"].tolist(),
            frame["to_bank"].tolist(),
            frame["to_account"].tolist(),
            frame["amount_paid"].astype("float64").tolist(),
            frame["pay_currency"].tolist(),
            frame["amount_received"].astype("float64").tolist(),
            frame["receiving_currency"].tolist(),
            frame["pay_format"].tolist(),
            strict=True,
        )
    ]


def _values(extractor: CausalFeatureExtractor, row: Row) -> tuple[float, ...]:
    return extractor.extract_and_update(cast(TransactionEvent, row)).values


def hour_features(rows: Sequence[Row], start: datetime) -> dict[int, tuple[float, ...]]:
    """Features of the payments from `start` on. Earlier rows only build the history."""
    extractor = CausalFeatureExtractor(max_window_hours=6)
    found = {}
    for row in rows:
        values = _values(extractor, row)
        if row.event_time >= start:
            found[row.key] = values
    return found


def features_with_attack(
    rows: Sequence[Row],
    base: dict[int, tuple[float, ...]],
    attack: Sequence[Row],
    start: datetime,
) -> dict[int, tuple[float, ...]]:
    """The hour's features after the attack is added.

    A payment's features depend on the history of its two accounts only. So only payments that
    share an account with the attack can change, and only they are worked out again.
    """
    hit = {a for r in attack for a in (r.from_account, r.to_account)}
    changed = [
        r for r in rows if r.event_time >= start and (r.from_account in hit or r.to_account in hit)
    ]
    needed = hit | {a for r in changed for a in (r.from_account, r.to_account)}
    context = [r for r in rows if r.from_account in needed or r.to_account in needed]
    again = hour_features(sorted([*context, *attack], key=lambda r: r.event_time), start)
    new = {r.key: again[r.key] for r in (*changed, *attack)}
    return {**base, **new}


def squeeze_rows(pattern: Pattern, start: datetime, first_id: int) -> list[Row]:
    return [
        Row(
            first_id + i, e.event_time, e.from_bank, e.from_account, e.to_bank, e.to_account,
            float(e.amount_paid), e.pay_currency, float(e.amount_received), e.receiving_currency,
            e.pay_format,
        )
        for i, e in enumerate(squeeze(pattern, start))
    ]  # fmt: skip


class History:
    """Alerts from earlier days, and how often chance alone looks as focused as an hour does.

    `random` draws single alerts from anywhere. `block` draws alerts that followed each other,
    so ordinary bursts count as ordinary.
    """

    def __init__(self, alerts: Sequence[AlertAccounts], seed: int) -> None:
        self.alerts = list(alerts)
        self.seed = seed
        self._draws: dict[int, dict[str, list[float]]] = {}

    @staticmethod
    def measures(alerts: Sequence[AlertAccounts]) -> dict[str, float]:
        return {
            "share": account_share(alerts),
            "busiest": account_share(alerts, top_n=1) * len(alerts),
            "linked": float(linked_alerts(alerts)),
        }

    def _drawn(self, count: int) -> dict[str, list[float]]:
        if count not in self._draws:
            rng = random.Random(self.seed * 100_003 + count)
            drawn: dict[str, list[float]] = {}
            for _ in range(DRAWS):
                first = rng.randrange(len(self.alerts) - count + 1)
                for way, sample in (
                    ("random", rng.sample(self.alerts, count)),
                    ("block", self.alerts[first : first + count]),
                ):
                    for name, value in self.measures(sample).items():
                        drawn.setdefault(f"{name}_{way}", []).append(value)
            self._draws[count] = drawn
        return self._draws[count]

    def chance(self, alerts: Sequence[AlertAccounts]) -> dict[str, float]:
        """How often draws of the same size are at least as focused. Small means unusual."""
        names = [f"{m}_{w}" for m in ("share", "busiest", "linked") for w in ("random", "block")]
        if not alerts or len(alerts) > len(self.alerts):
            return dict.fromkeys(names, 1.0)
        now = self.measures(alerts)
        drawn = self._drawn(len(alerts))
        return {
            n: (1 + sum(v >= now[n.split("_")[0]] for v in drawn[n])) / (1 + DRAWS) for n in names
        }


def log(text: str, began: float = time.monotonic()) -> None:
    print(f"[{time.monotonic() - began:6.0f}s] {text}", file=sys.stderr, flush=True)


def load_network(source: Path) -> pd.DataFrame:
    """All payments in time order, without the last days, which are mostly laundering."""
    frame = pd.concat(read_transactions(source), ignore_index=True)
    frame = frame.sort_values("event_time", kind="stable", ignore_index=True)
    return frame[frame["event_time"] < LAST_DAY_END]


def all_features(frame: pd.DataFrame, step: int = 250_000) -> NDArray[np.float32]:
    extractor = CausalFeatureExtractor(max_window_hours=6)
    out = np.empty((len(frame), len(FEATURE_NAMES)), dtype=np.float32)
    done = 0
    for first in range(0, len(frame), step):
        for row in rows_of(frame.iloc[first : first + step]):
            out[done] = _values(extractor, row)
            done += 1
    return out


def scores_of(model: FraudModel, table: dict[int, tuple[float, ...]], wrong: bool) -> Floats:
    matrix = np.asarray(list(table.values()), dtype=np.float64)
    return model.predict_proba_batch(damage(matrix) if wrong else matrix)


def pick_hours(frame: pd.DataFrame, inside: NDArray[np.bool_]) -> list[datetime]:
    """Full hours with at least half the usual number of payments."""
    hours = frame["event_time"].dt.floor("h")
    usual = hours.value_counts().median()
    counts = hours[inside].value_counts()
    edges = {counts.index.min(), counts.index.max()}
    return sorted(h.to_pydatetime() for h, n in counts.items() if n >= usual / 2 and h not in edges)


def run(
    frame: pd.DataFrame, patterns: Sequence[Pattern], split: str, seed: int = 7
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Every attack in every release, beside the same hour without the attack."""
    n = len(frame)
    train, practice = int(n * 0.6), int(n * 0.8)
    labels = frame["label"].to_numpy(dtype=np.int64)
    log(f"{n} payments, {labels.sum()} laundering")
    x = all_features(frame)
    log("features ready")

    def learn(name: str, matrix: NDArray[Any]) -> FraudModel:
        return train_xgboost_model(
            matrix[:train], labels[:train], matrix[train:practice], labels[train:practice],
            name, seed=seed,
        )  # fmt: skip

    good = learn("network", x)
    limit = good.metadata.alert_limit
    log(f"good model: limit {limit}, best practice F1 {good.metadata.validation_f1:.4f}")
    wrong_unit = learn("wrong-unit", damage(x))
    log(f"wrong-unit model: limit {wrong_unit.metadata.alert_limit}")

    # History is always newer than training and older than the tested hours.
    middle = (train + practice) // 2
    old = slice(train, middle) if split == "practice" else slice(train, practice)
    new = slice(middle, practice) if split == "practice" else slice(practice, n)
    old_scores = good.predict_proba_batch(x[old].astype(np.float64))
    old_alerts = old_scores >= limit
    past = frame.iloc[old][old_alerts]
    history = History(
        list(zip(past["from_account"].tolist(), past["to_account"].tolist(), strict=True)), seed
    )
    rate = float(old_alerts.mean())
    cut = mapped_limit(wrong_unit.predict_proba_batch(damage(x[old].astype(np.float64))), rate)
    facts: dict[str, Any] = {
        "seed": seed,
        "payments": n,
        "alert_limit": limit,
        "practice_f1": round(good.metadata.validation_f1, 4),
        "wrong_unit_alert_limit": wrong_unit.metadata.alert_limit,
        "history_alerts": len(history.alerts),
        "alert_rate": rate,
    }
    if split == "test":
        said = good.predict_proba_batch(x[new].astype(np.float64)) >= limit
        f1, precision, recall = binary_f1_precision_recall(
            labels[new].tolist(), said.astype(int).tolist()
        )
        facts |= {"test_f1": f1, "test_precision": precision, "test_recall": recall}
    log(json.dumps(facts))

    inside = np.zeros(n, dtype=bool)
    inside[new] = True
    hours = pick_hours(frame, inside)
    first, last = frame["event_time"].iloc[new].min(), frame["event_time"].iloc[new].max()
    chosen = [
        p
        for p in patterns
        if len(p.payments) >= MIN_PATTERN and first <= p.payments[0].event_time <= last
    ]
    rng = np.random.default_rng([seed, 2])
    plan: dict[datetime, list[Pattern]] = {h: [] for h in hours}
    for pattern in chosen:
        for pick in rng.permutation(len(hours))[:REPEATS]:
            plan[hours[pick]].append(pattern)
    log(f"{len(hours)} hours, {len(chosen)} patterns, each in {REPEATS} hours")

    def measured(
        names: Sequence[AlertAccounts], mask: NDArray[np.bool_], part: str
    ) -> dict[str, Any]:
        said = [p for p, yes in zip(names, mask, strict=True) if yes]
        out: dict[str, Any] = {f"n_{part}": len(said)}
        out |= {f"{k}_{part}": round(v, 4) for k, v in history.measures(said).items()}
        out |= {f"p_{k}_{part}": round(v, 4) for k, v in history.chance(said).items()}
        return out

    times = frame["event_time"]
    table: list[dict[str, Any]] = []
    for number, start in enumerate(hours):
        window = frame[(times >= start - HISTORY) & (times < start + HOUR)]
        # The hour as it is, with whatever laundering it holds.
        real = window[window["event_time"] >= start]
        real_alerts = good.predict_proba_batch(x[real.index.to_numpy()].astype(np.float64)) >= limit
        real_pairs = list(zip(real["from_account"], real["to_account"], strict=True))
        table.append(
            {
                "case": "as_is", "hour": f"{start:%d-%H}", "payments": len(real), "extra": 0,
                "release": "none",
                "true_alerts": int((real_alerts & (real["label"].to_numpy() == 1)).sum()),
                **measured(real_pairs, real_alerts, "all"),
            }
        )  # fmt: skip

        rows = rows_of(window[window["label"] == 0])
        hour = [r for r in rows if r.event_time >= start]
        pairs = [(r.from_account, r.to_account) for r in hour]
        base = hour_features(rows, start)
        quiet = (scores_of(good, base, wrong=False), scores_of(wrong_unit, base, wrong=True))
        loosened = [(extra, loose_limit(quiet[0], limit, extra)) for extra in EXTRA]

        def add(
            case: dict[str, Any],
            names: Sequence[AlertAccounts],
            scores: tuple[Floats, Floats],
            mine: NDArray[np.bool_],
            loosened: Sequence[tuple[int, float | None]] = loosened,
            hour_name: str = f"{start:%d-%H}",
        ) -> None:
            normal = scores[0] >= limit
            releases = [("loose_limit", e, scores[0] >= at, normal) for e, at in loosened if at]
            releases.append(
                (
                    "wrong_unit",
                    -1,
                    scores[1] >= wrong_unit.metadata.alert_limit,
                    scores[1] >= cut,
                )
            )
            for release, extra, alerts, mapped in releases:
                table.append(
                    {
                        **case, "hour": hour_name, "payments": len(names), "release": release,
                        "extra": extra, "found_now": int((alerts & mine).sum()),
                        "found_mapped": int((mapped & mine).sum()),
                        **measured(names, alerts, "all"),
                        **measured(names, alerts & normal, "kept"),
                        **measured(names, mapped, "map"),
                    }
                )  # fmt: skip

        add({"case": "quiet"}, pairs, quiet, np.zeros(len(pairs), dtype=bool))
        for pattern in plan[start]:
            attack = squeeze_rows(pattern, start, first_id=10**9)
            together = features_with_attack(rows, base, attack, start)
            both = (
                scores_of(good, together, wrong=False),
                scores_of(wrong_unit, together, wrong=True),
            )
            names = [*pairs, *((r.from_account, r.to_account) for r in attack)]
            mine = np.arange(len(names)) >= len(pairs)
            found = int((both[0][mine] >= limit).sum())
            case = {
                "case": "attack", "pattern": pattern.pattern_id, "kind": pattern.kind,
                "size": len(pattern.payments), "found": found,
            }  # fmt: skip
            if found >= MIN_FOUND:
                add(case, names, both, mine)
            else:  # the model missed it, so there is nothing that a release could hide
                table.append({**case, "hour": f"{start:%d-%H}", "release": "missed", "extra": 0})
        log(f"hour {number + 1} of {len(hours)} done")
    return pd.DataFrame(table), facts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["practice"])
    parser.add_argument("--source", type=Path, default=Path("data/HI-Small_Trans.csv"))
    parser.add_argument("--patterns", type=Path, default=Path("data/HI-Small_Patterns.txt"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--rows", action="store_true", help="also print every row")
    args = parser.parse_args()
    result, facts = run(load_network(args.source), read_patterns(args.patterns), args.split)
    args.out.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out / f"network_{args.split}.csv", index=False)
    if args.rows:
        print("ROWS-BEGIN")
        print(result.to_csv(index=False))
        print("ROWS-END")
    print(json.dumps(facts, indent=2))


if __name__ == "__main__":
    main()
