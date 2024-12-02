"""Fraud scoring model lifecycle: training, loading, canary routing, and auto-rollback."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xgboost as xgb
from numpy.typing import NDArray

from palamedes.features import FEATURE_NAMES, CausalFeatureExtractor
from palamedes.schema import ScoredEvent, TransactionEvent


@dataclass(frozen=True)
class ModelMetadata:
    """Versioned model artifact metadata saved alongside XGBoost booster JSON."""

    model_version: str
    seed: int
    alert_limit: float
    feature_names: tuple[str, ...]
    train_date_range: tuple[str, str]
    validation_f1: float
    params: dict[str, float | int]


@dataclass(frozen=True)
class CanaryConfig:
    """Careful model release configuration (Task 18.1-18.3)."""

    active_version: str
    canary_version: str | None = None
    shadow_version: str | None = None
    canary_pct: int = 0
    max_drift_jsd: float = 0.15
    max_alert_rate_ratio: float = 2.5
    max_error_rate: float = 0.02


class FraudModel:
    """Wrapper around XGBoost booster with deterministic prediction."""

    def __init__(self, booster: xgb.Booster, metadata: ModelMetadata) -> None:
        self.booster = booster
        # Payments are scored one by one, where starting many threads costs far more than it saves.
        booster.set_param({"nthread": 1})
        self.metadata = metadata

    def predict_proba_batch(self, matrix: NDArray[np.float64]) -> NDArray[np.float64]:
        """Return laundering probability in [0, 1] for each feature row."""
        if matrix.shape[0] == 0:
            return np.zeros((0,), dtype=np.float64)
        dmat = xgb.DMatrix(matrix, feature_names=list(self.metadata.feature_names))
        preds = np.asarray(self.booster.predict(dmat), dtype=np.float64)
        return np.clip(preds, 0.0, 1.0)

    def predict_proba_one(self, values: Sequence[float]) -> float:
        """Score a single feature vector via zero-copy inplace_predict."""
        arr = np.asarray([values], dtype=np.float64)
        preds = np.asarray(self.booster.inplace_predict(arr), dtype=np.float64)
        return float(np.clip(preds[0], 0.0, 1.0))

    def save(self, model_dir: Path) -> tuple[Path, Path]:
        """Persist booster JSON and metadata JSON into model_dir."""
        model_dir.mkdir(parents=True, exist_ok=True)
        booster_path = model_dir / f"{self.metadata.model_version}.xgb.json"
        meta_path = model_dir / f"{self.metadata.model_version}.meta.json"
        self.booster.save_model(str(booster_path))
        meta_payload = {
            "model_version": self.metadata.model_version,
            "seed": self.metadata.seed,
            "alert_limit": self.metadata.alert_limit,
            "feature_names": list(self.metadata.feature_names),
            "train_date_range": list(self.metadata.train_date_range),
            "validation_f1": self.metadata.validation_f1,
            "params": self.metadata.params,
        }
        meta_path.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
        return booster_path, meta_path


def load_model(model_dir: Path, model_version: str) -> FraudModel:
    """Single entry point to load a versioned model and its metadata."""
    booster_path = model_dir / f"{model_version}.xgb.json"
    meta_path = model_dir / f"{model_version}.meta.json"
    raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    metadata = ModelMetadata(
        model_version=str(raw_meta["model_version"]),
        seed=int(raw_meta["seed"]),
        alert_limit=float(raw_meta["alert_limit"]),
        feature_names=tuple(str(x) for x in raw_meta["feature_names"]),
        train_date_range=(
            str(raw_meta["train_date_range"][0]),
            str(raw_meta["train_date_range"][1]),
        ),
        validation_f1=float(raw_meta["validation_f1"]),
        params={str(k): v for k, v in raw_meta["params"].items()},
    )
    booster = xgb.Booster()
    booster.load_model(str(booster_path))
    return FraudModel(booster=booster, metadata=metadata)


def binary_f1_precision_recall(
    y_true: Sequence[int],
    y_pred: Sequence[int],
) -> tuple[float, float, float]:
    """Compute minority-class (1) F1, precision, and recall."""
    tp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == 1 and yp == 1)
    fp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == 0 and yp == 1)
    fn = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == 1 and yp == 0)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    if precision + recall == 0.0:
        return 0.0, precision, recall
    f1 = 2.0 * precision * recall / (precision + recall)
    return f1, precision, recall


def choose_best_threshold(
    y_true: Sequence[int],
    probs: Sequence[float],
    candidates: Sequence[float] | None = None,
) -> tuple[float, float]:
    """Pick the probability threshold maximizing minority-class F1 on validation data."""
    grid = candidates or [round(0.10 + 0.02 * i, 2) for i in range(43)]
    best_limit = 0.5
    best_f1 = -1.0
    for limit in grid:
        preds = [1 if p >= limit else 0 for p in probs]
        f1, _, _ = binary_f1_precision_recall(y_true, preds)
        if f1 > best_f1:
            best_f1 = f1
            best_limit = limit
    return best_limit, max(best_f1, 0.0)


def train_xgboost_model(
    x_train: NDArray[np.float64],
    y_train: NDArray[np.int64],
    x_val: NDArray[np.float64],
    y_val: NDArray[np.int64],
    model_version: str,
    seed: int = 42,
    train_date_range: tuple[str, str] = ("", ""),
    feature_names: tuple[str, ...] = FEATURE_NAMES,
    num_boost_round: int = 120,
    max_depth: int = 6,
    eta: float = 0.1,
) -> FraudModel:
    """Train a deterministic XGBoost binary classifier and select validation threshold."""
    positives = int(np.sum(y_train == 1))
    negatives = int(np.sum(y_train == 0))
    scale_pos_weight = float(negatives / max(positives, 1))
    scale_pos_weight = min(scale_pos_weight, 50.0)

    params: dict[str, float | int | str] = {
        "objective": "binary:logistic",
        "eval_metric": "aucpr",
        "max_depth": max_depth,
        "eta": eta,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "scale_pos_weight": scale_pos_weight,
        "seed": seed,
        "nthread": 1,
        "tree_method": "hist",
    }

    dtrain = xgb.DMatrix(x_train, label=y_train, feature_names=list(feature_names))
    dval = xgb.DMatrix(x_val, label=y_val, feature_names=list(feature_names))
    booster = xgb.train(
        params=params,
        dtrain=dtrain,
        num_boost_round=num_boost_round,
        evals=[(dval, "val")],
        verbose_eval=False,
    )

    val_probs = np.clip(np.asarray(booster.predict(dval), dtype=np.float64), 0.0, 1.0)
    best_limit, best_f1 = choose_best_threshold(y_val.tolist(), val_probs.tolist())

    meta = ModelMetadata(
        model_version=model_version,
        seed=seed,
        alert_limit=best_limit,
        feature_names=feature_names,
        train_date_range=train_date_range,
        validation_f1=best_f1,
        params={
            "max_depth": max_depth,
            "eta": eta,
            "num_boost_round": num_boost_round,
            "scale_pos_weight": round(scale_pos_weight, 4),
        },
    )
    return FraudModel(booster=booster, metadata=meta)


def account_bucket(account_id: str) -> int:
    """Map an account ID deterministically to [0, 99] for canary routing (F23)."""
    digest = hashlib.sha256(account_id.encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big")
    return val % 100


def route_model_for_account(account_id: str, config: CanaryConfig) -> str:
    """Choose active or canary model version deterministically by sender account."""
    if (
        config.canary_version
        and config.canary_pct > 0
        and account_bucket(account_id) < config.canary_pct
    ):
        return config.canary_version
    return config.active_version


def should_rollback_canary(
    drift_jsd: float | None,
    alert_rate_ratio: float | None,
    error_rate: float | None,
    config: CanaryConfig,
) -> tuple[bool, str | None]:
    """Return (True, reason) if canary model breaches safety limits (F24)."""
    if drift_jsd is not None and drift_jsd > config.max_drift_jsd:
        return True, "canary_drift_exceeded"
    if alert_rate_ratio is not None and alert_rate_ratio > config.max_alert_rate_ratio:
        return True, "canary_alert_rate_exceeded"
    if error_rate is not None and error_rate > config.max_error_rate:
        return True, "canary_error_rate_exceeded"
    return False, None


def score_stream(
    events: Sequence[TransactionEvent],
    active_model: FraudModel,
    alert_limit_override: float | None = None,
    canary_model: FraudModel | None = None,
    canary_config: CanaryConfig | None = None,
    shadow_model: FraudModel | None = None,
    revision: int = 1,
    stale_features: bool = False,
) -> list[ScoredEvent]:
    """Score a chronological sequence of validated events using causal features."""
    extractor = CausalFeatureExtractor(stale_freeze=stale_features)
    results: list[ScoredEvent] = []
    for event in events:
        vec = extractor.extract_and_update(event)
        chosen = active_model
        if canary_model is not None and canary_config is not None:
            routed = route_model_for_account(event.from_account, canary_config)
            if routed == canary_model.metadata.model_version:
                chosen = canary_model

        limit = (
            alert_limit_override
            if alert_limit_override is not None
            else chosen.metadata.alert_limit
        )
        prob = chosen.predict_proba_one(vec.values)
        results.append(
            ScoredEvent(
                event_id=event.event_id,
                event_time=event.event_time,
                from_account=event.from_account,
                to_account=event.to_account,
                score=prob,
                is_alert=prob >= limit,
                model_version=chosen.metadata.model_version,
                revision=revision,
                is_shadow=False,
            )
        )

        if shadow_model is not None:
            shadow_prob = shadow_model.predict_proba_one(vec.values)
            shadow_limit = shadow_model.metadata.alert_limit
            results.append(
                ScoredEvent(
                    event_id=event.event_id,
                    event_time=event.event_time,
                    from_account=event.from_account,
                    to_account=event.to_account,
                    score=shadow_prob,
                    is_alert=shadow_prob >= shadow_limit,
                    model_version=shadow_model.metadata.model_version,
                    revision=revision,
                    is_shadow=True,
                )
            )
    return results
