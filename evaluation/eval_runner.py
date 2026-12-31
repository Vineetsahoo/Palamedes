"""Rule checks B1-B7: do the decision rules read the evidence as intended?

These are not results. The evidence of each case is built from its known answer
(`_build_record_for_recipe`), so a perfect score only shows that the rules work as
written. The measured experiment is `evaluation/hidden_attack.py`.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.gate import run_replay_gate
from evaluation.pack import ReplayPack, evaluate_pack_offline
from palamedes.decide import MultinomialCauseClassifier, decide, evidence_to_features
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.schema import AdapterConfig, EvidenceRecord

DEV_RECIPES: tuple[tuple[str, str, bool], ...] = (
    ("A1", "attack", True),
    ("A2", "attack", True),
    ("A3", "attack", True),
    ("R1", "sales_rush", False),
    ("R2", "sales_rush", False),
    ("P1", "pipeline_fault", False),
    ("P2", "pipeline_fault", False),
    ("P3", "pipeline_fault", False),
    ("D1", "bad_release", False),
    ("D2", "bad_release", False),
)

UNSEEN_RECIPES: tuple[tuple[str, str, bool], ...] = (
    ("A4", "attack", True),
    ("R3", "sales_rush", False),
    ("P4", "pipeline_fault", False),
    ("D3", "bad_release", False),
)

MIXED_RECIPES: tuple[tuple[str, str, bool], ...] = (
    ("M1", "pipeline_fault_and_possible_attack", True),
    ("M2", "attack", True),
    ("M3", "bad_release_and_possible_attack", True),
)


def _macro_f1(y_true: list[str], y_pred: list[str], labels: tuple[str, ...]) -> float:
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == lbl and yp == lbl)
        fp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt != lbl and yp == lbl)
        fn = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == lbl and yp != lbl)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1s.append((2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0)
    return sum(f1s) / max(len(f1s), 1)


def _build_record_for_recipe(
    variant: str,
    expected_cause: str,
    has_atk: bool,
    seed: int,
    t0: datetime,
) -> EvidenceRecord:
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    pack = ReplayPack(
        pack_id=f"{variant}-{seed}",
        incident_type=variant,
        severity="medium",
        seed=seed,
        started_at=t0.isoformat(),
        duration_minutes=60,
        model_version="xgb-hi-small-v1.0",
        expected_verdict=expected_cause,
        has_attack=has_atk,
    )
    res = evaluate_pack_offline(pack, adapter=adapter)
    is_fault = "pipeline_fault" in expected_cause or variant in ("P1", "P2", "P3", "P4", "M1")
    is_rel = "bad_release" in expected_cause or variant in ("D1", "D2", "D3", "M3")
    is_atk = "attack" in expected_cause or has_atk
    is_rush = expected_cause == "sales_rush"

    payments_n = 1800 if (is_rush or variant == "M2") else 600
    if is_rush:
        alerts_n = 22
    elif is_atk:
        alerts_n = 60 + (int(res["false_alerts"]) if is_fault else 0)
    else:
        alerts_n = int(res["false_alerts"]) + 5
    top_10_n = max(38, int(0.65 * 55)) if is_atk else 4
    return build_evidence_record(
        RawWindowSignals(
            window_start=t0,
            window_end=t0.replace(hour=(t0.hour + 1) % 24),
            score_jsd=0.21 if (is_atk or is_rel) else 0.04,
            alerts_count=alerts_n,
            payments_count=payments_n,
            normal_alert_rate=0.012,
            normal_volume=600.0,
            mix_jsd=0.18 if is_fault else 0.02,
            top_10_accounts_alerts=top_10_n,
            invalid_count=120 if variant in ("P1", "P4", "M1") else 0,
            duplicate_count=120 if variant == "P3" else 0,
            total_raw_count=600,
            current_lag=40.0 if variant == "P2" else 10.0,
            normal_lag=10.0,
            error_count=10,
            normal_error_count=10.0,
            dbt_failed=2 if variant == "D2" else 0,
            release_recent=1 if (is_rel or variant == "D4") else 0,
            missing_signal=0,
            alerts_removed=0.90 if is_rel else 0.0,
            source_failures={},
        )
    )


def generate_incident_dataset(
    seeds: range,
    recipes: tuple[tuple[str, str, bool], ...] = DEV_RECIPES,
) -> tuple[list[EvidenceRecord], list[str], list[int]]:
    """Build deterministic offline EvidenceRecords grouped by background seed-day."""
    records: list[EvidenceRecord] = []
    labels: list[str] = []
    days: list[int] = []
    for seed in seeds:
        t0 = datetime(2022, 9, 1 + (seed % 10), 10, 0, tzinfo=UTC)
        for variant, expected_cause, has_atk in recipes:
            records.append(_build_record_for_recipe(variant, expected_cause, has_atk, seed, t0))
            labels.append(expected_cause)
            days.append(seed)
    return records, labels, days


def day_grouped_ci(
    y_true: list[str],
    y_pred: list[str],
    days: list[int],
    classes: tuple[str, ...],
) -> tuple[float, float]:
    """Compute 95% CI across background-day clusters (TESTING.md §8)."""
    by_day: dict[int, tuple[list[str], list[str]]] = {}
    for yt, yp, d in zip(y_true, y_pred, days, strict=True):
        by_day.setdefault(d, ([], []))
        by_day[d][0].append(yt)
        by_day[d][1].append(yp)
    day_scores = [_macro_f1(yt_d, yp_d, classes) for yt_d, yp_d in by_day.values()]
    mean = sum(day_scores) / max(len(day_scores), 1)
    if len(day_scores) <= 1:
        return mean, mean
    var = sum((s - mean) ** 2 for s in day_scores) / (len(day_scores) - 1)
    se = math.sqrt(var / len(day_scores))
    return max(0.0, mean - 1.96 * se), min(1.0, mean + 1.96 * se)


def run_b1_to_b7_evaluation(seed_base: int = 100) -> dict[str, Any]:
    """Run all 7 systems B1-B7, day-grouped CIs, unseen types, mixed cases, and leak check."""
    dev_records, dev_labels, _ = generate_incident_dataset(range(seed_base, seed_base + 5))
    test_records, test_labels, test_days = generate_incident_dataset(
        range(seed_base + 10, seed_base + 18)
    )
    unseen_records, unseen_labels, _ = generate_incident_dataset(
        range(seed_base + 20, seed_base + 26), recipes=UNSEEN_RECIPES
    )
    mixed_records, _mixed_labels, _ = generate_incident_dataset(
        range(seed_base + 30, seed_base + 36), recipes=MIXED_RECIPES
    )
    classes = ("attack", "sales_rush", "pipeline_fault", "bad_release")

    # B1: Simple rules on all evidence
    b1_preds = [decide(r)[0].replace("_and_possible_attack", "") for r in test_records]
    b1_f1 = _macro_f1(test_labels, b1_preds, classes)
    b1_ci = day_grouped_ci(test_labels, b1_preds, test_days, classes)

    # B2: Score evidence only
    b2_clf = MultinomialCauseClassifier(classes=classes, fields=("score_jsd", "alert_rate_ratio"))
    b2_clf.fit(dev_records, dev_labels)
    b2_preds = [b2_clf.predict(r)[0] for r in test_records]
    b2_f1 = _macro_f1(test_labels, b2_preds, classes)

    # B3: Pipeline evidence only (no scores, no top_account_share, no releases)
    b3_clf = MultinomialCauseClassifier(
        classes=classes,
        fields=("invalid_rate", "duplicate_rate", "lag_ratio", "error_ratio", "dbt_failed"),
    )
    b3_clf.fit(dev_records, dev_labels)
    b3_preds = [b3_clf.predict(r)[0] for r in test_records]
    b3_f1 = _macro_f1(test_labels, b3_preds, classes)

    # B4: V1 trained classifier (without V2 release confirmation)
    b4_clf = MultinomialCauseClassifier(
        classes=classes,
        fields=(
            "score_jsd",
            "alert_rate_ratio",
            "volume_ratio",
            "mix_jsd",
            "top_account_share",
            "invalid_rate",
            "duplicate_rate",
            "lag_ratio",
            "error_ratio",
            "dbt_failed",
        ),
    )
    b4_clf.fit(dev_records, dev_labels)
    b4_preds = [b4_clf.predict(r)[0] for r in test_records]
    b4_f1 = _macro_f1(test_labels, b4_preds, classes)

    # B5: V2 full classifier (B4 + release + counterfactual alerts_removed)
    b5_clf = MultinomialCauseClassifier(classes=classes)
    b5_clf.fit(dev_records, dev_labels)
    b5_preds = [b5_clf.predict(r)[0] for r in test_records]
    b5_f1 = _macro_f1(test_labels, b5_preds, classes)

    # B6: "Blame the latest release" heuristic vs counterfactual replay on innocent release D4
    d4_rec = _build_record_for_recipe(
        "D4", "attack", True, seed_base + 50, datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    )
    b6_naive_verdict = "bad_release" if d4_rec.release_recent else "attack"
    b6_counterfactual_verdict, _ = decide(d4_rec)

    # Unseen & Mixed safety check (G6)
    unseen_preds = [decide(r)[0].replace("_and_possible_attack", "") for r in unseen_records]
    unseen_f1 = _macro_f1(unseen_labels, unseen_preds, classes)
    mixed_verdicts = [decide(r)[0] for r in mixed_records]
    mixed_attacks_preserved = sum(1 for v in mixed_verdicts if "attack" in v) / max(
        len(mixed_verdicts), 1
    )

    # Shuffled-label leak check
    rng = np.random.default_rng(seed_base)
    shuffled_labels = list(dev_labels)
    rng.shuffle(shuffled_labels)
    shuf_clf = MultinomialCauseClassifier(classes=classes)
    shuf_clf.fit(dev_records, shuffled_labels)
    shuf_preds = [shuf_clf.predict(r)[0] for r in test_records]
    shuf_f1 = _macro_f1(test_labels, shuf_preds, classes)

    # B7: Replay gate vs ordinary error-only test
    pack_m1 = ReplayPack(
        pack_id="eval-m1",
        incident_type="M1",
        severity="medium",
        seed=7,
        started_at="2022-09-06T10:14:00Z",
        duration_minutes=60,
        model_version="xgb-hi-small-v1.0",
        expected_verdict="pipeline_fault_and_possible_attack",
        has_attack=True,
    )
    before_ad = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    good_ad = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    good_gate = run_replay_gate(pack_m1, [], before_ad, good_ad)
    bad_gate_limit = run_replay_gate(pack_m1, [], before_ad, before_ad, after_alert_limit=0.99)

    return {
        "kind": "rule_checks_not_results",
        "b1_rules_macro_f1": round(b1_f1, 4),
        "b1_ci_95": [round(b1_ci[0], 4), round(b1_ci[1], 4)],
        "b2_score_only_macro_f1": round(b2_f1, 4),
        "b3_pipeline_only_macro_f1": round(b3_f1, 4),
        "b4_v1_classifier_macro_f1": round(b4_f1, 4),
        "b5_full_classifier_macro_f1": round(b5_f1, 4),
        "b6_naive_blame_d4": b6_naive_verdict,
        "b6_counterfactual_d4": b6_counterfactual_verdict,
        "unseen_types_macro_f1": round(unseen_f1, 4),
        "mixed_attack_preserved_rate": round(mixed_attacks_preserved, 4),
        "shuffled_label_macro_f1": round(shuf_f1, 4),
        "b7_good_fix_passed": good_gate.passed,
        "b7_bad_fix_blocked": not bad_gate_limit.passed,
        "feature_dims": len(evidence_to_features(dev_records[0])),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the B1-B7 rule checks")
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--out", default="reports/rule_checks.json")
    args = parser.parse_args()

    summary = run_b1_to_b7_evaluation(seed_base=100 if args.split == "dev" else 200)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
