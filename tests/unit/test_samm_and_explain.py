"""Unit tests for SAMM JSD, drift detector, snapshot recovery, and explanation model."""

from __future__ import annotations

import math

import numpy as np

from palamedes.explain import explain_window_shift, validate_explanation_by_removal
from palamedes.samm import ScoreDrift, categorical_mix_jsd, jsd, make_edges, seasonal_baseline_ratio


def test_jsd_bounds_identical_and_disjoint() -> None:
    assert abs(jsd([10.0, 20.0, 30.0], [10.0, 20.0, 30.0])) < 1e-12
    disjoint = jsd([100.0, 0.0], [0.0, 100.0])
    assert abs(disjoint - math.log(2.0)) < 1e-9


def test_score_drift_detects_shift_and_restores_snapshot() -> None:
    rng = np.random.default_rng(7)
    val_scores = rng.beta(0.6, 12.0, size=1000).tolist()
    edges = make_edges(val_scores)
    det = ScoreDrift(edges=edges, n_t=100, n_r=300, pct=95.0, every=25, hold=3, warmup=20)

    for s in rng.beta(0.6, 12.0, size=1200):
        det.update(float(s))

    snap = det.snapshot()
    restored = ScoreDrift.from_snapshot(snap)

    # Feed shifted distribution to both
    alarms_orig = []
    alarms_rest = []
    for s in rng.beta(4.0, 2.0, size=600):
        r1 = det.update(float(s))
        r2 = restored.update(float(s))
        if r1 is not None:
            alarms_orig.append(r1.alarm)
        if r2 is not None:
            alarms_rest.append(r2.alarm)

    assert alarms_orig == alarms_rest
    assert any(alarms_orig)


def test_explanation_model_puts_currency_in_top_three() -> None:
    rng = np.random.default_rng(11)
    names = ["amount", "pay_currency_code", "pay_format_code", "hour_sin", "timestamp"]
    ref_rows = [
        [float(rng.normal(100, 10)), 1.0, 2.0, float(rng.uniform(-1, 1)), float(i)]
        for i in range(150)
    ]
    tgt_rows = [
        [
            float(rng.normal(100, 10)),
            0.0 if i % 2 == 0 else 8.0,
            2.0,
            float(rng.uniform(-1, 1)),
            float(150 + i),
        ]
        for i in range(150)
    ]
    exp = explain_window_shift(ref_rows, tgt_rows, names, seed=11)
    top3 = [c.feature_name for c in exp.ranked_features[:3]]
    assert "timestamp" not in [c.feature_name for c in exp.ranked_features]
    assert "pay_currency_code" in top3

    ref_scores = rng.uniform(0.01, 0.1, size=100).tolist()
    tgt_scores = (rng.uniform(0.01, 0.1, size=70).tolist()) + (
        rng.uniform(0.7, 0.95, size=30).tolist()
    )
    base_j, top_j, rand_j = validate_explanation_by_removal(
        ref_scores, tgt_scores, tgt_rows[:100], names
    )
    assert top_j <= base_j
    assert top_j <= rand_j


def test_categorical_mix_and_seasonal_ratio() -> None:
    m_same = categorical_mix_jsd([("Wire", "US Dollar")] * 10, [("Wire", "US Dollar")] * 10)
    assert m_same is not None and m_same < 1e-9
    ratio = seasonal_baseline_ratio(300.0, [90.0, 100.0, 110.0])
    assert ratio == 3.0


def test_spear_adaptive_threshold_detects_shift_and_snapshots() -> None:
    rng = np.random.default_rng(19)
    val_scores = rng.beta(0.6, 12.0, size=1000).tolist()
    edges = make_edges(val_scores)
    det = ScoreDrift(
        edges=edges,
        n_t=100,
        n_r=300,
        pct=95.0,
        every=25,
        hold=3,
        warmup=20,
        threshold_mode="spear",
    )

    for s in rng.beta(0.6, 12.0, size=1200):
        det.update(float(s))

    snap = det.snapshot()
    assert snap.threshold_mode == "spear"
    assert snap.spear_limit is not None and snap.spear_limit > 0.0

    restored = ScoreDrift.from_snapshot(snap)
    assert restored.threshold_mode == "spear"
    assert any(
        (r := restored.update(float(s))) is not None and r.alarm
        for s in rng.beta(4.0, 2.0, size=600)
    )
