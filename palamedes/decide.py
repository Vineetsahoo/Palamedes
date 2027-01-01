"""Cause decision rules and trained classifier baseline (G4, G5, G6)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from palamedes.concentration import MIN_ALERTS
from palamedes.schema import EvidenceRecord

VERDICT_CLASSES: tuple[str, ...] = (
    "attack",
    "sales_rush",
    "pipeline_fault",
    "bad_release",
    "undetermined",
)

EVIDENCE_VECTOR_FIELDS: tuple[str, ...] = (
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
    "release_recent",
    "missing_signal",
    "alerts_removed",
)


@dataclass(frozen=True)
class DecideConfig:
    """Thresholds loaded from config/decide.yml."""

    fault_limits: Mapping[str, float] = field(
        default_factory=lambda: {
            "invalid_rate": 0.01,
            "duplicate_rate": 0.01,
            "lag_ratio": 3.0,
            "error_ratio": 3.0,
            "dbt_failed": 1.0,
            "missing_signal": 1.0,
        }
    )
    alerts_removed_threshold: float = 0.80
    top_account_share_threshold: float = 0.30
    alert_rate_ratio_threshold: float = 2.0
    volume_ratio_threshold: float = 1.5
    volume_alert_rate_max_threshold: float = 1.5
    release_growth_threshold: float = 2.0


def _evidence_value(record: EvidenceRecord, name: str) -> float | None:
    raw = getattr(record, name)
    if raw is None:
        return None
    return float(raw)


def decide(
    evidence: EvidenceRecord,
    config: DecideConfig | None = None,
) -> tuple[str, tuple[str, ...]]:
    """Rule baseline returning (verdict, reasons).

    Safety invariant (G6): technical fault/release evidence NEVER suppresses
    attack evidence when alerts are concentrated in few accounts, before or
    after the alerts of a bad release are removed.
    """
    cfg = config or DecideConfig()

    fault_reasons: list[str] = []
    for key, limit in cfg.fault_limits.items():
        val = _evidence_value(evidence, key)
        if val is not None and val >= limit:
            fault_reasons.append(key)

    removed = (
        evidence.alerts_removed is not None
        and evidence.alerts_removed >= cfg.alerts_removed_threshold
    )
    # Live only: a strong attack keeps its alerts, so the share removed can stay low.
    grew = (
        evidence.release_growth is not None
        and evidence.release_growth >= cfg.release_growth_threshold
    )
    release_confirmed = bool(evidence.release_recent) and (removed or grew)
    # A few unrelated alerts always fit into ten accounts, so the share alone is no sign of an
    # attack when the linked check found nothing. When it did not run, the share still counts.
    beyond_chance = (
        evidence.linked_share is None
        or evidence.linked_chance is None  # too little history to compare with
        or evidence.linked_share > evidence.linked_chance
    )
    unrelated = evidence.linked_count is not None and not (
        evidence.linked_count >= MIN_ALERTS and beyond_chance
    )
    few_accounts = (
        evidence.top_account_share is not None
        and evidence.top_account_share >= cfg.top_account_share_threshold
        and not unrelated
    )
    rate_up = (
        evidence.alert_rate_ratio is not None
        and evidence.alert_rate_ratio >= cfg.alert_rate_ratio_threshold
    )

    # Second look: false alerts can bury an attack, so check the alerts that remain (version 4).
    seen_again = (
        release_confirmed
        and evidence.share_left is not None
        and evidence.share_left_chance is not None
        and evidence.share_left > evidence.share_left_chance
    )

    if release_confirmed or fault_reasons:
        cause = "bad_release" if release_confirmed else "pipeline_fault"
        release_reason = "alerts_removed" if removed or not grew else "release_growth"
        reasons = ([release_reason] if release_confirmed else []) + fault_reasons
        if few_accounts or seen_again:
            attack_reasons = (["top_account_share"] if few_accounts else []) + (
                ["share_left"] if seen_again else []
            )
            return f"{cause}_and_possible_attack", tuple(reasons + attack_reasons)
        return cause, tuple(reasons)

    if rate_up and few_accounts:
        return "attack", ("alert_rate_ratio", "top_account_share")

    if (
        evidence.volume_ratio is not None
        and evidence.volume_ratio >= cfg.volume_ratio_threshold
        and evidence.alert_rate_ratio is not None
        and evidence.alert_rate_ratio < cfg.volume_alert_rate_max_threshold
        and not few_accounts
    ):
        return "sales_rush", ("volume_ratio",)

    return "undetermined", ()


def evidence_to_features(
    record: EvidenceRecord,
    fields: Sequence[str] = EVIDENCE_VECTOR_FIELDS,
) -> list[float]:
    """Convert an EvidenceRecord into a numeric vector with missingness indicators."""
    vec: list[float] = []
    for name in fields:
        val = _evidence_value(record, name)
        if val is None:
            vec.append(0.0)
            vec.append(1.0)  # explicit missingness flag so None != 0
        else:
            vec.append(val)
            vec.append(0.0)
    return vec


class MultinomialCauseClassifier:
    """Lightweight L2-regularized multinomial logistic classifier over evidence records."""

    def __init__(
        self,
        classes: tuple[str, ...] = VERDICT_CLASSES,
        fields: Sequence[str] = EVIDENCE_VECTOR_FIELDS,
    ) -> None:
        self.classes = classes
        self.fields = tuple(fields)
        self.weights: np.ndarray | None = None
        self.bias: np.ndarray | None = None
        self.mean: np.ndarray | None = None
        self.scale: np.ndarray | None = None

    def fit(
        self,
        records: Sequence[EvidenceRecord],
        labels: Sequence[str],
        epochs: int = 300,
        lr: float = 0.08,
        reg: float = 0.01,
    ) -> None:
        """Fit multinomial logistic regression on development incidents."""
        if len(records) != len(labels) or not records:
            raise ValueError("Records and labels must be non-empty and equal length")

        class_to_idx = {c: i for i, c in enumerate(self.classes)}
        x_mat = np.array([evidence_to_features(r, self.fields) for r in records], dtype=float)
        fallback_idx = class_to_idx.get("undetermined", 0)
        y_idx = np.array([class_to_idx.get(lbl, fallback_idx) for lbl in labels])

        mean = x_mat.mean(axis=0)
        std = x_mat.std(axis=0)
        std = np.where(std < 1e-6, 1.0, std)
        x_norm = (x_mat - mean) / std

        n_samples, n_features = x_norm.shape
        n_classes = len(self.classes)
        w = np.zeros((n_features, n_classes), dtype=float)
        b = np.zeros(n_classes, dtype=float)

        y_onehot = np.zeros((n_samples, n_classes), dtype=float)
        y_onehot[np.arange(n_samples), y_idx] = 1.0

        for _ in range(epochs):
            logits = x_norm @ w + b
            logits -= logits.max(axis=1, keepdims=True)
            exp_l = np.exp(logits)
            probs = exp_l / exp_l.sum(axis=1, keepdims=True)
            diff = (probs - y_onehot) / n_samples
            w -= lr * (x_norm.T @ diff + reg * w)
            b -= lr * diff.sum(axis=0)

        self.weights = w
        self.bias = b
        self.mean = mean
        self.scale = std

    def predict(
        self,
        evidence: EvidenceRecord,
        config: DecideConfig | None = None,
    ) -> tuple[str, float, tuple[str, ...]]:
        """Predict cause + confidence, still enforcing safety invariant G6."""
        if self.weights is None or self.bias is None or self.mean is None or self.scale is None:
            verdict, reasons = decide(evidence, config)
            return verdict, 1.0, reasons

        x = np.array(evidence_to_features(evidence, self.fields), dtype=float)
        x_norm = (x - self.mean) / self.scale
        logits = x_norm @ self.weights + self.bias
        logits -= logits.max()
        exp_l = np.exp(logits)
        probs = exp_l / exp_l.sum()
        best_idx = int(np.argmax(probs))
        pred = self.classes[best_idx]
        conf = float(probs[best_idx])

        cfg = config or DecideConfig()
        few_accounts = (
            evidence.top_account_share is not None
            and evidence.top_account_share >= cfg.top_account_share_threshold
        )
        # Never hide attack evidence behind a technical cause
        if pred in ("pipeline_fault", "bad_release") and few_accounts:
            pred = f"{pred}_and_possible_attack"

        # Reasons are top measured non-zero contributing fields
        rule_verdict, rule_reasons = decide(evidence, cfg)
        reasons_list: list[str] = list(rule_reasons)
        if not reasons_list:
            contrib: list[tuple[float, str]] = []
            for idx, field_name in enumerate(self.fields):
                val = _evidence_value(evidence, field_name)
                if val is None:
                    continue
                weight_mag = abs(float(self.weights[idx * 2, best_idx]))
                score = weight_mag * abs(float(x_norm[idx * 2]))
                if math.isfinite(score) and score > 0.0:
                    contrib.append((score, field_name))
            contrib.sort(reverse=True)
            reasons_list = [name for _, name in contrib[:3]]
        if not reasons_list and rule_verdict != "undetermined":
            reasons_list = list(rule_reasons)

        return pred, conf, tuple(reasons_list)
