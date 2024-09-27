"""Pure evidence collector assembling all 13 metrics and explicit unavailable reasons."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from palamedes.schema import EvidenceRecord


@dataclass(frozen=True)
class RawWindowSignals:
    """Raw inputs collected by a service or offline runner for one target window."""

    window_start: datetime
    window_end: datetime
    score_jsd: float | None
    alerts_count: int
    payments_count: int
    normal_alert_rate: float | None
    normal_volume: float | None
    mix_jsd: float | None
    top_10_accounts_alerts: int | None
    invalid_count: int
    duplicate_count: int
    total_raw_count: int
    current_lag: float | None
    normal_lag: float | None
    error_count: int | None
    normal_error_count: float | None
    dbt_failed: int | None
    release_recent: int
    missing_signal: int | None
    alerts_removed: float | None
    source_failures: dict[str, str]


def count_alerts_touching_top_accounts(
    alert_accounts: Sequence[tuple[str, str]], top_n: int = 10
) -> int:
    """Count alerts whose sender or receiver is one of the top_n most-alerted accounts."""
    per_account = Counter(account for pair in alert_accounts for account in set(pair))
    top = {account for account, _ in per_account.most_common(top_n)}
    return sum(1 for pair in alert_accounts if not top.isdisjoint(pair))


def _safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 0.0:
        return None
    return numerator / denominator


def build_evidence_record(signals: RawWindowSignals) -> EvidenceRecord:
    """Build a complete EvidenceRecord where missing sources stay None with reasons."""
    unavailable: dict[str, str] = dict(signals.source_failures)

    # Alert rate ratio
    alert_rate_ratio: float | None = None
    if signals.payments_count > 0 and signals.normal_alert_rate is not None:
        if signals.normal_alert_rate > 0.0:
            current_rate = signals.alerts_count / signals.payments_count
            alert_rate_ratio = current_rate / signals.normal_alert_rate
        else:
            unavailable.setdefault("alert_rate_ratio", "zero_baseline_alert_rate")
    else:
        unavailable.setdefault("alert_rate_ratio", "insufficient_payments_or_baseline")

    # Volume ratio
    volume_ratio = _safe_ratio(float(signals.payments_count), signals.normal_volume)
    if volume_ratio is None:
        unavailable.setdefault("volume_ratio", "missing_volume_baseline")

    # Top account share
    top_account_share: float | None = None
    if signals.top_10_accounts_alerts is None:
        unavailable.setdefault("top_account_share", "missing_account_alert_breakdown")
    elif signals.alerts_count == 0:
        top_account_share = 0.0
    else:
        top_account_share = min(1.0, signals.top_10_accounts_alerts / signals.alerts_count)

    # Invalid and duplicate rates
    invalid_rate: float | None = None
    duplicate_rate: float | None = None
    if signals.total_raw_count > 0:
        invalid_rate = signals.invalid_count / signals.total_raw_count
        duplicate_rate = signals.duplicate_count / signals.total_raw_count
    else:
        unavailable.setdefault("invalid_rate", "no_raw_events_in_window")
        unavailable.setdefault("duplicate_rate", "no_raw_events_in_window")

    # Consumer lag ratio
    lag_ratio = _safe_ratio(signals.current_lag, signals.normal_lag)
    if lag_ratio is None:
        unavailable.setdefault("lag_ratio", "kafka_lag_unavailable")

    # Error log ratio (Missing != 0 when Elasticsearch is down)
    error_ratio: float | None = None
    if signals.error_count is None:
        unavailable.setdefault("error_ratio", "elasticsearch_down")
    elif signals.normal_error_count is None or signals.normal_error_count <= 0.0:
        unavailable.setdefault("error_ratio", "missing_error_baseline")
    else:
        error_ratio = signals.error_count / signals.normal_error_count

    if signals.score_jsd is None:
        unavailable.setdefault("score_jsd", "detector_warming_up")
    if signals.mix_jsd is None:
        unavailable.setdefault("mix_jsd", "insufficient_mix_window")
    if signals.dbt_failed is None:
        unavailable.setdefault("dbt_failed", "dbt_run_pending")
    if signals.missing_signal is None:
        unavailable.setdefault("missing_signal", "heartbeat_not_enabled")
    if signals.alerts_removed is None:
        unavailable.setdefault("alerts_removed", "no_counterfactual_replay")

    return EvidenceRecord(
        schema_version=1,
        window_start=signals.window_start,
        window_end=signals.window_end,
        score_jsd=signals.score_jsd,
        alert_rate_ratio=alert_rate_ratio,
        volume_ratio=volume_ratio,
        mix_jsd=signals.mix_jsd,
        top_account_share=top_account_share,
        invalid_rate=invalid_rate,
        duplicate_rate=duplicate_rate,
        lag_ratio=lag_ratio,
        error_ratio=error_ratio,
        dbt_failed=signals.dbt_failed,
        release_recent=signals.release_recent,
        missing_signal=signals.missing_signal,
        alerts_removed=signals.alerts_removed,
        unavailable=unavailable,
    )
