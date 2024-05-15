"""Scorer handler: causal feature computation, shadow scoring, canary routing, auto-rollback."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from palamedes.features import CausalFeatureExtractor
from palamedes.model import (
    CanaryConfig,
    FraudModel,
    route_model_for_account,
    should_rollback_canary,
)
from palamedes.schema import AdapterConfig, ScoredEvent, TransactionEvent, validate_and_adapt_event


class ScorerProcessor:
    """Stateful streaming scorer sharing the exact palamedes.features & model logic."""

    def __init__(
        self,
        active_model: FraudModel,
        canary_config: CanaryConfig,
        canary_model: FraudModel | None = None,
        shadow_model: FraudModel | None = None,
        alert_limit_override: float | None = None,
        revision: int = 1,
    ) -> None:
        self.active_model = active_model
        self.canary_config = canary_config
        self.canary_model = canary_model
        self.shadow_model = shadow_model
        self.alert_limit_override = alert_limit_override
        self.revision = revision
        self.extractor = CausalFeatureExtractor()
        self.canary_rolled_back = False

    def check_canary_health(
        self,
        drift_jsd: float | None,
        alert_rate_ratio: float | None,
        error_rate: float | None,
    ) -> tuple[bool, str | None]:
        """Auto-revert canary to active_model if metrics breach guardrails (F24)."""
        triggered, reason = should_rollback_canary(
            drift_jsd, alert_rate_ratio, error_rate, self.canary_config
        )
        if triggered:
            self.canary_rolled_back = True
            self.canary_config = CanaryConfig(
                active_version=self.canary_config.active_version,
                canary_version=None,
                shadow_version=self.canary_config.shadow_version,
                canary_pct=0,
            )
        return triggered, reason

    def score_event(self, event: TransactionEvent) -> list[dict[str, object]]:
        """Compute causal features and emit primary (+ optional shadow) score payloads."""
        vec = self.extractor.extract_and_update(event)
        chosen = self.active_model
        if not self.canary_rolled_back and self.canary_model is not None:
            routed = route_model_for_account(event.from_account, self.canary_config)
            if routed == self.canary_model.metadata.model_version:
                chosen = self.canary_model

        limit = (
            self.alert_limit_override
            if self.alert_limit_override is not None
            else chosen.metadata.alert_limit
        )
        prob = chosen.predict_proba_one(vec.values)
        outputs = [
            self._serialize(
                ScoredEvent(
                    event_id=event.event_id,
                    event_time=event.event_time,
                    from_account=event.from_account,
                    to_account=event.to_account,
                    score=prob,
                    is_alert=prob >= limit,
                    model_version=chosen.metadata.model_version,
                    revision=self.revision,
                    is_shadow=False,
                )
            )
        ]

        if self.shadow_model is not None:
            s_prob = self.shadow_model.predict_proba_one(vec.values)
            outputs.append(
                self._serialize(
                    ScoredEvent(
                        event_id=event.event_id,
                        event_time=event.event_time,
                        from_account=event.from_account,
                        to_account=event.to_account,
                        score=s_prob,
                        is_alert=s_prob >= self.shadow_model.metadata.alert_limit,
                        model_version=self.shadow_model.metadata.model_version,
                        revision=self.revision,
                        is_shadow=True,
                    )
                )
            )
        return outputs

    def process_raw_valid(self, payload: Mapping[str, object]) -> list[dict[str, object]]:
        """Adapt a tx.valid JSON dict and score it."""
        res = validate_and_adapt_event(
            payload,
            AdapterConfig(accepted_schema_versions=(1,)),
            datetime.now(UTC),
        )
        if res.event is None:
            return []
        return self.score_event(res.event)

    @staticmethod
    def _serialize(scored: ScoredEvent) -> dict[str, object]:
        return {
            "event_id": str(scored.event_id),
            "event_time": scored.event_time.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "from_account": scored.from_account,
            "to_account": scored.to_account,
            "score": round(scored.score, 6),
            "is_alert": scored.is_alert,
            "model_version": scored.model_version,
            "revision": scored.revision,
            "is_shadow": scored.is_shadow,
        }
