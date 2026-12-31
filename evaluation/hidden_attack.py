"""Does a bad release hide a laundering attack? (design section 4)

    python -m evaluation.hidden_attack practice
    python -m evaluation.hidden_attack test --final     # once, by the owner

Every evidence value comes from model scores and account names. Labels are used to train the
model, to build the hours and to mark the answers, and never as evidence.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from evaluation.ibm_data import Pattern, frame_to_events, read_patterns
from palamedes.concentration import AlertAccounts, account_share, second_look
from palamedes.decide import decide
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.features import FEATURE_NAMES, CausalFeatureExtractor
from palamedes.model import FraudModel, train_xgboost_model
from palamedes.schema import TransactionEvent

LEVELS = (0, 1, 2, 3, 5, 10)
METHODS = ("A", "B", "C", "D", "E", "F", "G")
MIN_PATTERN = 8
PER_KIND = 5
MIN_FOUND = 5  # fewer alerts than this on the attack: the model missed it, nothing was hidden
SHARE_LIMIT = 0.30
MAX_WRONG = 0.10
HISTORY = timedelta(hours=6)
HOUR = timedelta(hours=1)
WRONG_UNIT = 100.0
# After 10 September, HI-Small holds 1,108 payments and most are laundering, against 0.1%
# before. A split that includes them is trivial (arXiv 2605.18913), so they are left out.
LAST_DAY_END = datetime(2022, 9, 11, tzinfo=UTC)
AMOUNT_COLUMNS = (0, 1)  # log amounts paid and received
SUM_COLUMNS = tuple(i for i, name in enumerate(FEATURE_NAMES) if "_sum_" in name)

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Bank:
    """One bank's payments with their features, scores and time split."""

    name: str
    events: list[TransactionEvent]
    labels: NDArray[np.int64]
    features: Floats
    part: NDArray[np.int64]  # 0 train, 1 practice, 2 test


def squeeze(pattern: Pattern, start: datetime) -> list[TransactionEvent]:
    """Replay a pattern inside one hour. Only the clock times change."""
    first = pattern.payments[0].event_time
    span = (pattern.last_time - first).total_seconds()
    count = len(pattern.payments)
    moved = []
    for i, ev in enumerate(pattern.payments):
        share = (ev.event_time - first).total_seconds() / span if span > 0 else 0.0
        seconds = share * (3590 - count) + i  # one second apart at least, so order never changes
        moved.append(replace(ev, event_time=start + timedelta(seconds=seconds)))
    return moved


def loose_limit(normal_scores: Floats, good_limit: float, extra: int) -> float | None:
    """The lower alert limit that adds `extra` false alerts. None when there are not enough."""
    if extra <= 0:
        return good_limit
    below = np.sort(normal_scores[normal_scores < good_limit])[::-1]
    return float(below[extra - 1]) if len(below) >= extra else None


def mapped_limit(new_scores: Floats, usual_rate: float) -> float:
    """Method G: the limit at which a new model raises its alerts at the usual rate.

    This is the idea of score mapping in Feedzai's MUSE (arXiv 2602.11776), written by us in its
    simplest form. It needs no labels.
    """
    wanted = round(usual_rate * len(new_scores))
    values, counts = np.unique(new_scores, return_counts=True)
    total = np.cumsum(counts[::-1])[::-1]  # alerts at each possible limit
    fit = values[total <= wanted]
    return float(fit[0]) if len(fit) else math.inf


def wilson(hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% range for a share."""
    if total == 0:
        return 0.0, 1.0
    p = hits / total
    scale = 1 + z * z / total
    middle = (p + z * z / (2 * total)) / scale
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / scale
    return max(0.0, middle - half), min(1.0, middle + half)


def damage(features: Floats) -> Floats:
    """The same features as if every amount had arrived in the wrong unit."""
    wrong = features.copy()
    for column in (*AMOUNT_COLUMNS, *SUM_COLUMNS):
        wrong[:, column] = np.log1p(np.expm1(wrong[:, column]) * WRONG_UNIT)
    return wrong


def features_of(events: Sequence[TransactionEvent]) -> Floats:
    extractor = CausalFeatureExtractor(max_window_hours=6)
    out = np.empty((len(events), len(FEATURE_NAMES)), dtype=np.float64)
    for i, event in enumerate(events):
        out[i] = extractor.extract_and_update(event).values
    return out


def load_banks(frames: Mapping[str, pd.DataFrame]) -> list[Bank]:
    """Features for each bank from its own view, split 60/20/20 by one shared clock."""
    frames = {name: f[f["event_time"] < LAST_DAY_END] for name, f in frames.items()}
    times = pd.concat([f["event_time"] for f in frames.values()]).sort_values()
    cut_train = times.iloc[int(len(times) * 0.6)]
    cut_practice = times.iloc[int(len(times) * 0.8)]
    banks = []
    for number, (name, frame) in enumerate(sorted(frames.items())):
        events = frame_to_events(frame, first_id=(number + 1) * 10**12)
        when = frame["event_time"]
        part = np.where(when < cut_train, 0, np.where(when < cut_practice, 1, 2)).astype(np.int64)
        labels = frame["label"].to_numpy(dtype=np.int64)
        banks.append(Bank(name, events, labels, features_of(events), part))
    return banks


def train_models(banks: Sequence[Bank], seed: int) -> tuple[FraudModel, FraudModel]:
    """The good model, and the same model trained on amounts in the wrong unit."""
    x = np.concatenate([b.features for b in banks])
    y = np.concatenate([b.labels for b in banks])
    part = np.concatenate([b.part for b in banks])
    train, practice = part == 0, part == 1
    good = train_xgboost_model(
        x[train], y[train], x[practice], y[practice], "five-banks", seed=seed
    )
    wrong = damage(x)
    bad = train_xgboost_model(
        wrong[train], y[train], wrong[practice], y[practice], "wrong-unit", seed=seed
    )
    return good, bad


def quiet_hours(bank: Bank, part: int) -> list[datetime]:
    """Full hours of one time part with normal volume and no attack of their own.

    Labels may choose the hours. They are never evidence.
    """
    hours = pd.Series([e.event_time for e in bank.events]).dt.floor("h")
    usual = hours[bank.part == 0].value_counts().median()
    inside = hours[bank.part == part]
    counts = inside.value_counts()
    edges = {inside.min(), inside.max()}  # a part may begin or end in the middle of an hour
    laundering = hours[(bank.part == part) & (bank.labels == 1)].value_counts()
    return sorted(
        h.to_pydatetime()
        for h, n in counts.items()
        if n >= usual / 2 and h not in edges and laundering.get(h, 0) < MIN_FOUND
    )


def without_originals(
    events: Sequence[TransactionEvent], pattern: Pattern
) -> list[TransactionEvent]:
    """Remove the pattern's own payments, so that it never meets itself."""

    def key(e: TransactionEvent) -> tuple[object, ...]:
        return e.event_time, e.from_account, e.to_account, e.amount_paid

    originals = {key(e) for e in pattern.payments}
    return [e for e in events if key(e) not in originals]


def pick_patterns(
    patterns: Sequence[Pattern], start: datetime, end: datetime, rng: np.random.Generator
) -> list[Pattern]:
    """Up to PER_KIND patterns of each kind that start inside one time part.

    A pattern may run past the end of its part. Its payments are then newer than the training
    days, so nothing leaks backwards.
    """
    chosen: list[Pattern] = []
    for kind in sorted({p.kind for p in patterns}):
        fit = [
            p
            for p in patterns
            if p.kind == kind
            and len(p.payments) >= MIN_PATTERN
            and start <= p.payments[0].event_time < end
        ]
        order = rng.permutation(len(fit))[:PER_KIND]
        chosen.extend(fit[i] for i in sorted(order))
    return chosen


def _pairs(events: Sequence[TransactionEvent], mask: NDArray[np.bool_]) -> list[AlertAccounts]:
    return [(e.from_account, e.to_account) for e, hit in zip(events, mask, strict=True) if hit]


def _answers(
    current: list[AlertAccounts],
    kept: list[AlertAccounts],
    calm: list[AlertAccounts],
    payments: int,
    calm_rate: float,
    start: datetime,
    seed: int,
) -> dict[str, Any]:
    """What each method says about one hour. Method B needs a tuned limit and comes later."""
    share = account_share(current)
    first = second_look(current, calm, seed)
    second = second_look(kept, calm, seed)
    normal = calm_rate * payments
    extra = len(current) - normal
    removed = min(1.0, (len(current) - len(kept)) / extra) if extra > 0 else 0.0
    evidence = build_evidence_record(
        RawWindowSignals(
            window_start=start,
            window_end=start + HOUR,
            score_jsd=None,
            alerts_count=len(current),
            payments_count=payments,
            normal_alert_rate=calm_rate,
            normal_volume=float(payments),
            mix_jsd=None,
            top_10_accounts_alerts=round(share * len(current)),
            invalid_count=0,
            duplicate_count=0,
            total_raw_count=payments,
            current_lag=None,
            normal_lag=None,
            error_count=None,
            normal_error_count=None,
            dbt_failed=None,
            release_recent=1,
            missing_signal=None,
            alerts_removed=removed,
            source_failures={},
            second_look=second,
        )
    )
    verdict = decide(evidence)[0]
    return {
        "alerts": len(current),
        "alerts_left": len(kept),
        "alerts_removed": round(removed, 4),
        "share": round(share, 4),
        "share_left": round(account_share(kept), 4),
        "chance_limit": second.chance_limit,
        "verdict": verdict,
        "says_A": share >= SHARE_LIMIT,
        "says_C": account_share(kept) >= SHARE_LIMIT,
        "says_D": first.attack is True,
        "says_E": second.attack is True,
        "too_few_E": second.attack is None,
        "says_F": "attack" in verdict,
    }


def tune_lower_limit(practice: pd.DataFrame) -> float:
    """Method B: the limit that keeps most attacks visible with at most 10% wrong warnings."""
    attacks = practice[practice["has_attack"] & practice["enough_alerts"]]["share"]
    quiet = practice[~practice["has_attack"]]["share"]
    best: tuple[float, float] | None = None
    for limit in np.arange(0.01, 1.001, 0.01):
        wrong = float((quiet >= limit).mean()) if len(quiet) else 0.0
        found = float((attacks >= limit).mean()) if len(attacks) else 0.0
        if wrong <= MAX_WRONG and (best is None or found > best[0]):
            best = (found, float(round(limit, 2)))
    return best[1] if best else 1.0


def run_split(
    frames: Mapping[str, pd.DataFrame],
    patterns: Sequence[Pattern],
    split: str,
    seed: int = 7,
    settings: Mapping[str, Any] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Run every attack hour and its quiet twin. Practice also tunes method B."""
    if split not in ("practice", "test"):
        raise ValueError("split must be practice or test")
    if split == "test" and settings is None:
        raise ValueError("Tune on the practice days first")
    part = 1 if split == "practice" else 2
    banks = load_banks(frames)
    good, wrong_unit = train_models(banks, seed)
    limit = good.metadata.alert_limit
    rng = np.random.default_rng([seed, part])

    calm: dict[str, list[AlertAccounts]] = {}
    calm_rate: dict[str, float] = {}
    hours: dict[str, list[datetime]] = {}
    mapped_cut: dict[str, float] = {}
    for bank in banks:
        earlier = bank.part == part - 1  # the calm history always comes before the tested days
        scores = good.predict_proba_batch(bank.features[earlier])
        events = [e for e, inside in zip(bank.events, earlier, strict=True) if inside]
        calm[bank.name] = _pairs(events, scores >= limit)
        calm_rate[bank.name] = max(float((scores >= limit).mean()), 1e-6)
        hours[bank.name] = quiet_hours(bank, part)
        broken = wrong_unit.predict_proba_batch(bank.features[earlier])
        mapped_cut[bank.name] = mapped_limit(broken, calm_rate[bank.name])

    times = [
        e.event_time for b in banks for e, p in zip(b.events, b.part, strict=True) if p == part
    ]
    chosen = pick_patterns(patterns, min(times), max(times) + HOUR, rng)
    rows: list[dict[str, Any]] = []
    for number, pattern in enumerate(chosen):
        bank = banks[number % len(banks)]
        if not hours[bank.name]:
            continue
        start = hours[bank.name][int(rng.integers(len(hours[bank.name])))]
        end = start + HOUR
        around = without_originals(
            [e for e in bank.events if start - HISTORY <= e.event_time < end], pattern
        )
        moved = squeeze(pattern, start)
        attack_ids = {e.event_id for e in moved}
        for has_attack in (True, False):
            events = around + (moved if has_attack else [])
            events.sort(key=lambda e: e.event_time)
            matrix = features_of(events)
            inside = np.array([e.event_time >= start for e in events])
            hour = [e for e, keep in zip(events, inside, strict=True) if keep]
            is_attack = np.array([e.event_id in attack_ids for e in hour], dtype=bool)
            scores = good.predict_proba_batch(matrix[inside])
            if has_attack:
                found = int((scores[is_attack] >= limit).sum())
                hour_limits = {
                    level: loose_limit(scores[~is_attack], limit, level * found) for level in LEVELS
                }
            # Score mapping puts a loosened limit back where it was, because the scores are the same.
            releases: list[tuple[str, int, NDArray[np.bool_], NDArray[np.bool_]]] = [
                ("loose_limit", level, scores >= loose, scores >= limit)
                for level, loose in hour_limits.items()
                if loose is not None
            ]
            damaged = wrong_unit.predict_proba_batch(matrix[inside])
            releases.append(
                (
                    "wrong_unit",
                    -1,
                    damaged >= wrong_unit.metadata.alert_limit,
                    damaged >= mapped_cut[bank.name],
                )
            )
            for release, level, alerts, mapped in releases:
                kept = alerts & (scores >= limit)
                rows.append(
                    {
                        "split": split,
                        "bank": bank.name,
                        "pattern_id": pattern.pattern_id,
                        "kind": pattern.kind,
                        "size": len(pattern.payments),
                        "hour": start.isoformat(),
                        "release": release,
                        "level": level,
                        "has_attack": has_attack,
                        "attack_alerts": found,
                        "attack_alerts_now": int((alerts & is_attack).sum()),
                        "attack_alerts_mapped": int((mapped & is_attack).sum()),
                        "enough_alerts": found >= MIN_FOUND,
                        "payments": len(hour),
                        "says_G": account_share(_pairs(hour, mapped)) >= SHARE_LIMIT,
                        **_answers(
                            _pairs(hour, alerts),
                            _pairs(hour, kept),
                            calm[bank.name],
                            len(hour),
                            calm_rate[bank.name],
                            start,
                            seed,
                        ),
                    }
                )
    table = pd.DataFrame(rows)
    if settings is None:
        settings = {
            "seed": seed,
            "alert_limit": limit,
            "validation_f1": round(good.metadata.validation_f1, 4),
            "wrong_unit_alert_limit": wrong_unit.metadata.alert_limit,
            "lower_limit": tune_lower_limit(table),
        }
    table["says_B"] = table["share"] >= settings["lower_limit"]
    return table, dict(settings)


def summarise(table: pd.DataFrame) -> pd.DataFrame:
    """Attacks still reported and wrong warnings, for each release, level and method."""
    rows = []
    for (release, level), group in table.groupby(["release", "level"]):
        attacks = group[group["has_attack"] & group["enough_alerts"]]
        twins = group[~group["has_attack"]]
        for method in METHODS:
            seen, wrong = int(attacks[f"says_{method}"].sum()), int(twins[f"says_{method}"].sum())
            seen_low, seen_high = wilson(seen, len(attacks))
            wrong_low, wrong_high = wilson(wrong, len(twins))
            rows.append(
                {
                    "release": release,
                    "level": level,
                    "method": method,
                    "attack_hours": len(attacks),
                    "still_reported": seen / len(attacks) if len(attacks) else math.nan,
                    "reported_low": seen_low,
                    "reported_high": seen_high,
                    "quiet_hours": len(twins),
                    "wrong_warnings": wrong / len(twins) if len(twins) else math.nan,
                    "wrong_low": wrong_low,
                    "wrong_high": wrong_high,
                }
            )
    return pd.DataFrame(rows)


def final_run_allowed(settings: Path, result: Path, confirmed: bool) -> tuple[bool, str]:
    """The test days are opened once, on purpose, and only with settings fixed before."""
    if not settings.exists():
        return False, "Run the practice days first."
    if result.exists():
        return False, f"{result} exists. The test days were already used."
    if not confirmed:
        return False, "Add --final. This run happens once, and the owner starts it."
    return True, "ok"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["practice", "test"])
    parser.add_argument("--banks", type=Path, default=Path("data/banks"))
    parser.add_argument("--patterns", type=Path, default=Path("data/HI-Small_Patterns.txt"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()

    settings_file = args.out / "settings.json"
    result_file = args.out / f"hours_{args.split}.csv"
    settings = None
    if args.split == "test":
        allowed, why = final_run_allowed(settings_file, result_file, args.final)
        if not allowed:
            raise SystemExit(why)
        settings = json.loads(settings_file.read_text(encoding="utf-8"))
    frames = {
        p.stem.removeprefix("bank_"): pd.read_parquet(p) for p in args.banks.glob("bank_*.parquet")
    }
    if not frames:
        raise SystemExit("No banks found. Run evaluation.five_banks first.")
    table, used = run_split(frames, read_patterns(args.patterns), args.split, settings=settings)
    args.out.mkdir(parents=True, exist_ok=True)
    table.to_csv(result_file, index=False)
    summary = summarise(table)
    summary.to_csv(args.out / f"summary_{args.split}.csv", index=False)
    if args.split == "practice":
        settings_file.write_text(json.dumps(used, indent=2) + "\n", encoding="utf-8")
    print(summary.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
