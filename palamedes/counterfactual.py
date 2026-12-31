"""Counterfactual replay to confirm or clear suspect releases (Version 2, F19)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC

from palamedes.model import FraudModel, score_stream
from palamedes.schema import (
    AdapterConfig,
    ScoredEvent,
    TransactionEvent,
    validate_and_adapt_event,
)


@dataclass(frozen=True)
class CounterfactualResult:
    """Result of re-scoring window events on the previous version."""

    current_alerts: int
    previous_alerts: int
    baseline_normal_alerts: float
    alerts_removed: float
    release_confirmed: bool
    kept_alert_accounts: tuple[tuple[str, str], ...] = ()


def run_counterfactual_replay(
    raw_events: Sequence[dict[str, object]],
    current_adapter: AdapterConfig,
    previous_adapter: AdapterConfig,
    current_model: FraudModel,
    previous_model: FraudModel,
    current_alert_limit: float | None = None,
    previous_alert_limit: float | None = None,
    baseline_normal_alerts: float = 0.0,
    confirm_threshold: float = 0.80,
) -> CounterfactualResult:
    """Score the exact same events with the suspect part rolled back to its previous version.

    Only the suspect part changes; identical versions yield alerts_removed == 0.0.
    """
    if not raw_events:
        return CounterfactualResult(
            current_alerts=0,
            previous_alerts=0,
            baseline_normal_alerts=baseline_normal_alerts,
            alerts_removed=0.0,
            release_confirmed=False,
        )

    from datetime import datetime

    wall_ref = datetime(2026, 1, 1, tzinfo=UTC)

    def _alerts_with(
        adapter: AdapterConfig, model: FraudModel, limit_override: float | None
    ) -> list[ScoredEvent]:
        valid_events: list[TransactionEvent] = []
        for raw in raw_events:
            res = validate_and_adapt_event(raw, adapter, wall_ref)
            if res.event is not None:
                valid_events.append(res.event)
        scored = score_stream(valid_events, model, alert_limit_override=limit_override)
        return [s for s in scored if s.is_alert]

    current = _alerts_with(current_adapter, current_model, current_alert_limit)
    previous = _alerts_with(previous_adapter, previous_model, previous_alert_limit)
    current_ids = {s.event_id for s in current}
    kept = tuple((s.from_account, s.to_account) for s in previous if s.event_id in current_ids)
    cur_alerts, prev_alerts = len(current), len(previous)

    extra_cur = max(0.0, float(cur_alerts) - baseline_normal_alerts)
    if extra_cur <= 0.0:
        alerts_removed = 0.0
    else:
        removed = max(0.0, float(cur_alerts - prev_alerts))
        alerts_removed = min(1.0, removed / extra_cur)

    return CounterfactualResult(
        current_alerts=cur_alerts,
        previous_alerts=prev_alerts,
        baseline_normal_alerts=baseline_normal_alerts,
        alerts_removed=alerts_removed,
        release_confirmed=alerts_removed >= confirm_threshold,
        kept_alert_accounts=kept,
    )
