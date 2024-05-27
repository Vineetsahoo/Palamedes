"""Train, tune, and save the deterministic XGBoost fraud scoring model (Stage 2.3 & 2.4)."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from injector.attacks import generate_attack_events
from injector.core import make_normal_event
from palamedes.features import FEATURE_NAMES, CausalFeatureExtractor, time_split_indices
from palamedes.model import (
    FraudModel,
    binary_f1_precision_recall,
    load_model,
    train_xgboost_model,
)
from palamedes.schema import AdapterConfig, TransactionEvent, validate_and_adapt_event


def generate_synthetic_training_corpus(
    seed: int = 42,
    n_normal: int = 1200,
    n_attack_batches: int = 4,
) -> tuple[list[TransactionEvent], list[int]]:
    """Build a deterministic synthetic HI-Small-shaped corpus when data/hi_small.parquet is absent."""
    rng = np.random.default_rng(seed)
    start = datetime(2022, 9, 1, 0, 0, tzinfo=UTC)
    raw_rows: list[tuple[dict[str, object], int]] = []

    for i in range(n_normal):
        ts = start + timedelta(minutes=i * 3)
        raw_rows.append((make_normal_event(rng, ts), 0))

    for b in range(n_attack_batches):
        variant = ("A1", "A2", "A3", "A4")[b % 4]
        atk_start = start + timedelta(hours=8 + b * 14)
        evs, _, _ = generate_attack_events(variant, "medium", rng, atk_start, duration_minutes=60)
        for ev in evs:
            raw_rows.append((ev, 1))

    raw_rows.sort(key=lambda pair: str(pair[0]["event_time"]))
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    events: list[TransactionEvent] = []
    labels: list[int] = []
    for raw, lbl in raw_rows:
        res = validate_and_adapt_event(raw, adapter, start)
        if res.event is not None:
            events.append(res.event)
            labels.append(lbl)
    return events, labels


def train_and_save_model(
    model_dir: Path = Path("models"),
    model_version: str = "xgb-hi-small-v1.0",
    seed: int = 42,
    data_path: Path | None = None,
) -> tuple[FraudModel, dict[str, float]]:
    """Train XGBoost chronologically (60/20/20), evaluate once on test, and persist artifact."""
    if data_path is not None and data_path.exists():
        import pandas as pd

        df = pd.read_parquet(data_path)
        adapter = AdapterConfig(accepted_schema_versions=(1,))
        events = []
        labels = []
        wall = datetime(2026, 1, 1, tzinfo=UTC)
        for rec in df.to_dict(orient="records"):
            lbl = int(rec.pop("Is Laundering", rec.pop("is_laundering", 0)))
            res = validate_and_adapt_event(rec, adapter, wall)
            if res.event is not None:
                events.append(res.event)
                labels.append(lbl)
    else:
        events, labels = generate_synthetic_training_corpus(seed=seed)

    extractor = CausalFeatureExtractor()
    feat_rows = [extractor.extract_and_update(ev).values for ev in events]
    x_all = np.asarray(feat_rows, dtype=np.float64)
    y_all = np.asarray(labels, dtype=np.int64)

    train_idx, val_idx, test_idx = time_split_indices([ev.event_time for ev in events])
    model = train_xgboost_model(
        x_train=x_all[train_idx],
        y_train=y_all[train_idx],
        x_val=x_all[val_idx],
        y_val=y_all[val_idx],
        model_version=model_version,
        seed=seed,
        train_date_range=(
            events[train_idx[0]].event_time.isoformat(),
            events[train_idx[-1]].event_time.isoformat(),
        ),
        feature_names=FEATURE_NAMES,
    )
    model.save(model_dir)

    test_probs = model.predict_proba_batch(x_all[test_idx])
    test_preds = [1 if p >= model.metadata.alert_limit else 0 for p in test_probs]
    f1, prec, rec = binary_f1_precision_recall(y_all[test_idx].tolist(), test_preds)
    metrics = {
        "test_f1": f1,
        "test_precision": prec,
        "test_recall": rec,
        "alert_limit": model.metadata.alert_limit,
    }
    return load_model(model_dir, model_version), metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Palamedes fraud model")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--model-version", default="xgb-hi-small-v1.0")
    parser.add_argument("--model-dir", default="models")
    args = parser.parse_args()

    _, metrics = train_and_save_model(
        model_dir=Path(args.model_dir),
        model_version=args.model_version,
        seed=args.seed,
    )
    print(metrics)


if __name__ == "__main__":
    main()
