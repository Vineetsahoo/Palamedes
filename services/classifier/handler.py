"""Classifier handler: collects evidence, ranks failing steps, opens/updates incidents."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from palamedes.decide import DecideConfig
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.graph import (
    NodeStatus,
    PlatformNode,
    build_default_platform_graph,
    rank_failing_steps,
)
from palamedes.incidents import IncidentTracker
from palamedes.schema import EvidenceRecord, IncidentRecord


class ClassifierProcessor:
    """Bridges raw platform signals -> EvidenceRecord -> IncidentRecord + RankedSteps."""

    def __init__(
        self,
        decide_config: DecideConfig | None = None,
        calm_windows_to_close: int = 2,
        graph: Mapping[str, PlatformNode] | None = None,
    ) -> None:
        self.tracker = IncidentTracker(
            calm_windows_to_close=calm_windows_to_close,
            decide_config=decide_config,
        )
        self.graph = graph or build_default_platform_graph()

    def process_window(
        self,
        signals: RawWindowSignals,
        drift_alarm: bool,
        normal_alert_count: float | None,
        dbt_ready: bool = False,
        node_statuses: Mapping[str, NodeStatus] | None = None,
        symptom_node: str = "tx.scored",
        analyst_closed_at: datetime | None = None,
    ) -> tuple[EvidenceRecord, IncidentRecord | None]:
        """Build evidence, rank failing steps when abnormal, and update incident state."""
        evidence = build_evidence_record(signals)
        ranked: list[str] = []
        if node_statuses:
            ranked = [
                step.node_id
                for step in rank_failing_steps(self.graph, node_statuses, symptom_node=symptom_node)
            ]

        incident = self.tracker.process_window(
            evidence=evidence,
            drift_alarm=drift_alarm,
            alert_count=signals.alerts_count,
            normal_alert_count=normal_alert_count,
            dbt_ready=dbt_ready,
            failing_steps=ranked,
            analyst_closed_at=analyst_closed_at,
        )
        return evidence, incident
