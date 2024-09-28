"""Incident trigger evaluation, window grouping, and preliminary -> final lifecycle (F9, F11)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from palamedes.decide import DecideConfig, decide
from palamedes.schema import EvidenceRecord, IncidentRecord


@dataclass(frozen=True)
class TriggerResult:
    """Result of checking whether a window breaches any incident opening rule."""

    should_open: bool
    primary_trigger: str | None
    triggers: tuple[str, ...]


def evaluate_triggers(
    evidence: EvidenceRecord,
    drift_alarm: bool,
    alert_count: int,
    normal_alert_count: float | None,
) -> TriggerResult:
    """Check all four opening triggers from PLAN section 7.4."""
    fired: list[str] = []
    if drift_alarm:
        fired.append("drift")
    if (
        normal_alert_count is not None
        and normal_alert_count > 0.0
        and alert_count > 2.0 * normal_alert_count
    ):
        fired.append("alert_count")
    if evidence.invalid_rate is not None and evidence.invalid_rate > 0.01:
        fired.append("invalid_rate")
    if evidence.duplicate_rate is not None and evidence.duplicate_rate > 0.01:
        fired.append("duplicate_rate")
    if evidence.missing_signal is not None and evidence.missing_signal >= 1:
        fired.append("missing_signal")

    return TriggerResult(
        should_open=bool(fired),
        primary_trigger=fired[0] if fired else None,
        triggers=tuple(fired),
    )


def _make_deterministic_incident_id(window_start: datetime, trigger: str) -> UUID:
    """Generate a reproducible UUIDv5 from window_start and trigger."""
    ns = UUID("7b2e0a5c-6c1d-4d5f-9e3c-112233445566")
    key = f"{window_start.isoformat()}:{trigger}"
    # Deterministic UUIDv5 without random state
    import uuid

    return uuid.uuid5(ns, key)


class IncidentTracker:
    """Groups triggers across contiguous windows into one incident until two calm windows."""

    def __init__(
        self,
        calm_windows_to_close: int = 2,
        target_window_hours: int = 1,
        decide_config: DecideConfig | None = None,
    ) -> None:
        self.calm_windows_to_close = calm_windows_to_close
        self.target_window = timedelta(hours=target_window_hours)
        self.decide_config = decide_config or DecideConfig()
        self.open_incident: IncidentRecord | None = None
        self.calm_streak: int = 0
        self.history: list[IncidentRecord] = []

    def process_window(
        self,
        evidence: EvidenceRecord,
        drift_alarm: bool,
        alert_count: int,
        normal_alert_count: float | None,
        dbt_ready: bool = False,
        failing_steps: Sequence[str] = (),
        analyst_closed_at: datetime | None = None,
    ) -> IncidentRecord | None:
        """Process one window's evidence and return the active or newly closed incident."""
        trig = evaluate_triggers(evidence, drift_alarm, alert_count, normal_alert_count)
        verdict, reasons = decide(evidence, self.decide_config)
        stage = "final" if dbt_ready else "preliminary"

        if self.open_incident is None:
            if not trig.should_open:
                return None
            assert trig.primary_trigger is not None
            incident = IncidentRecord(
                incident_id=_make_deterministic_incident_id(
                    evidence.window_start, trig.primary_trigger
                ),
                opened_at=evidence.window_start,
                closed_at=None,
                trigger=trig.primary_trigger,
                verdict=verdict,
                stage=stage,
                confidence=None,
                reasons=reasons,
                failing_steps=tuple(failing_steps),
            )
            self.open_incident = incident
            self.calm_streak = 0
            return incident

        # Existing open incident: update verdict/stage without creating a second incident
        current = self.open_incident
        possible_attack = "attack" in current.verdict or "attack" in verdict

        # Safety invariant: once attack evidence appears during an incident, keep it visible
        merged_verdict = verdict
        if verdict == "undetermined":
            merged_verdict = current.verdict  # a calm window must not erase the known cause
        elif "attack" in current.verdict and "attack" not in verdict:
            if verdict in ("pipeline_fault", "bad_release"):
                merged_verdict = f"{verdict}_and_possible_attack"
            else:
                merged_verdict = current.verdict

        merged_reasons = tuple(dict.fromkeys(list(current.reasons) + list(reasons)))
        merged_stage = "final" if (current.stage == "final" or dbt_ready) else "preliminary"

        if trig.should_open or verdict != "undetermined":
            self.calm_streak = 0
        else:
            self.calm_streak += 1

        # An attack or possible_attack requires explicit analyst closure
        should_close = False
        close_time: datetime | None = None
        if analyst_closed_at is not None:
            should_close = True
            close_time = analyst_closed_at
        elif (
            not possible_attack
            and not trig.should_open
            and self.calm_streak >= self.calm_windows_to_close
        ):
            should_close = True
            close_time = evidence.window_end

        updated = IncidentRecord(
            incident_id=current.incident_id,
            opened_at=current.opened_at,
            closed_at=close_time if should_close else None,
            trigger=current.trigger,
            verdict=merged_verdict,
            stage=merged_stage,
            confidence=current.confidence,
            reasons=merged_reasons,
            feedback=current.feedback,
            failing_steps=tuple(failing_steps) if failing_steps else current.failing_steps,
        )

        if should_close:
            self.history.append(updated)
            self.open_incident = None
            self.calm_streak = 0
        else:
            self.open_incident = updated
        return updated
