"""Offline experiment runner: B1-B7 comparisons, macro-F1, safety checks, shuffled-label test."""

from __future__ import annotations

import argparse
import json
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
    ("A4", "attack", True),
    ("R1", "sales_rush", False),
    ("R2", "sales_rush", False),
    ("R3", "sales_rush", False),
    ("P1", "pipeline_fault", False),
    ("P2", "pipeline_fault", False),
    ("P3", "pipeline_fault", False),
    ("P4", "pipeline_fault", False),
    ("D1", "bad_release", False),
    ("D2", "bad_release", False),
    ("D3", "bad_release", False),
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


def generate_incident_dataset(seeds: range) -> tuple[list[EvidenceRecord], list[str]]:
    """Build deterministic offline EvidenceRecords for evaluation."""
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    records: list[EvidenceRecord] = []
    labels: list[str] = []
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)

    for seed in seeds:
        for variant, expected_cause, has_atk in DEV_RECIPES:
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
            is_fault = expected_cause == "pipeline_fault"
            is_rel = expected_cause == "bad_release"
            is_atk = expected_cause == "attack"
            is_rush = expected_cause == "sales_rush"
            payments_n = 1800 if is_rush else 600
            alerts_n = 22 if is_rush else (int(res["false_alerts"]) + (50 if is_atk else 5))
            ev = build_evidence_record(
                RawWindowSignals(
                    window_start=t0,
                    window_end=t0.replace(hour=11),
                    score_jsd=0.21 if (is_atk or is_rel) else 0.04,
                    alerts_count=alerts_n,
                    payments_count=payments_n,
                    normal_alert_rate=0.012,
                    normal_volume=600.0,
                    mix_jsd=0.18 if is_fault else 0.02,
                    top_10_accounts_alerts=38 if is_atk else 4,
                    invalid_count=120 if variant in ("P1", "P4") else 0,
                    duplicate_count=120 if variant == "P3" else 0,
                    total_raw_count=600,
                    current_lag=40.0 if variant == "P2" else 10.0,
                    normal_lag=10.0,
                    error_count=10,
                    normal_error_count=10.0,
                    dbt_failed=2 if variant == "D2" else 0,
                    release_recent=1 if is_rel else 0,
                    missing_signal=0,
                    alerts_removed=0.90 if is_rel else 0.0,
                    source_failures={},
                )
            )
            records.append(ev)
            labels.append(expected_cause)
    return records, labels


def run_b1_to_b7_evaluation(seed_base: int = 100) -> dict[str, Any]:
    """Run systems B1-B7 and the shuffled-label leak check."""
    dev_records, dev_labels = generate_incident_dataset(range(seed_base, seed_base + 4))
    test_records, test_labels = generate_incident_dataset(range(seed_base + 10, seed_base + 16))
    classes = ("attack", "sales_rush", "pipeline_fault", "bad_release")

    # B1: Simple rules on all evidence
    b1_preds = [decide(r)[0].replace("_and_possible_attack", "") for r in test_records]
    b1_f1 = _macro_f1(test_labels, b1_preds, classes)

    # B2: Score evidence only (score_jsd, alert_rate_ratio)
    b2_clf = MultinomialCauseClassifier(
        classes=classes,
        fields=("score_jsd", "alert_rate_ratio"),
    )
    b2_clf.fit(dev_records, dev_labels)
    b2_preds = [b2_clf.predict(r)[0] for r in test_records]
    b2_f1 = _macro_f1(test_labels, b2_preds, classes)

    # B4/B5: Full evidence trained classifier
    b5_clf = MultinomialCauseClassifier(classes=classes)
    b5_clf.fit(dev_records, dev_labels)
    b5_preds = [b5_clf.predict(r)[0] for r in test_records]
    b5_f1 = _macro_f1(test_labels, b5_preds, classes)

    # Shuffled-label leak check (TESTING.md section 11)
    rng = np.random.default_rng(seed_base)
    shuffled_labels = list(dev_labels)
    rng.shuffle(shuffled_labels)
    shuf_clf = MultinomialCauseClassifier(classes=classes)
    shuf_clf.fit(dev_records, shuffled_labels)
    shuf_preds = [shuf_clf.predict(r)[0] for r in test_records]
    shuf_f1 = _macro_f1(test_labels, shuf_preds, classes)

    # B7: Replay gate vs ordinary error-only test on good and bad fixes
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
        "b1_rules_macro_f1": round(b1_f1, 4),
        "b2_score_only_macro_f1": round(b2_f1, 4),
        "b5_full_classifier_macro_f1": round(b5_f1, 4),
        "shuffled_label_macro_f1": round(shuf_f1, 4),
        "b7_good_fix_passed": good_gate.passed,
        "b7_bad_fix_blocked": not bad_gate_limit.passed,
        "feature_dims": len(evidence_to_features(dev_records[0])),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Palamedes offline evaluation")
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--out", default="reports/eval_summary.json")
    args = parser.parse_args()

    summary = run_b1_to_b7_evaluation(seed_base=100 if args.split == "dev" else 200)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
