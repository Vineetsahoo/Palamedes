"""Unit tests for dependency graph ranking, counterfactual replay, and repair templates H1-H7."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from evaluation.train import train_and_save_model
from injector.mixed import inject_incident
from palamedes.counterfactual import run_counterfactual_replay
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.graph import (
    build_default_platform_graph,
    classify_node_heartbeat,
    rank_failing_steps,
)
from palamedes.repair import (
    RepairContext,
    propose_repair,
    validate_repair_proposal,
)
from palamedes.schema import AdapterConfig, IncidentRecord, RepairProposal


def test_dependency_graph_ranks_earliest_silent_and_unusual_first() -> None:
    graph = build_default_platform_graph()
    statuses = {
        "replayer": classify_node_heartbeat("replayer", 100.0, 100.0),
        "validator": classify_node_heartbeat("validator", 100.0, 100.0, error_count=25),
        "scorer": classify_node_heartbeat("scorer", 100.0, 80.0),
        "filebeat": classify_node_heartbeat("filebeat", 50.0, 0.0),
    }
    ranked = rank_failing_steps(graph, statuses, symptom_node="classifier")
    node_ids = [r.node_id for r in ranked]
    assert "filebeat" in node_ids[:2]
    assert "validator" in node_ids[:3]


def test_counterfactual_replay_clears_identical_versions(tmp_path: Path) -> None:
    model, _ = train_and_save_model(model_dir=tmp_path / "models", seed=42)
    batch_atk = inject_incident("A1", severity="medium", seed=7, log_path=None)
    batch_normal = inject_incident("R1", severity="easy", seed=7, log_path=None)
    adapter = AdapterConfig(accepted_schema_versions=(1,))

    res_same = run_counterfactual_replay(
        raw_events=batch_atk.events,
        current_adapter=adapter,
        previous_adapter=adapter,
        current_model=model,
        previous_model=model,
    )
    assert res_same.alerts_removed == 0.0
    assert res_same.release_confirmed is False

    res_bad_limit = run_counterfactual_replay(
        raw_events=batch_normal.events,
        current_adapter=adapter,
        previous_adapter=adapter,
        current_model=model,
        previous_model=model,
        current_alert_limit=0.01,
        previous_alert_limit=0.95,
    )
    assert res_bad_limit.alerts_removed >= 0.80
    assert res_bad_limit.release_confirmed is True


def test_repair_templates_and_forbidden_edits() -> None:
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    ev = build_evidence_record(
        RawWindowSignals(
            window_start=t0,
            window_end=t0 + timedelta(hours=1),
            score_jsd=0.2,
            alerts_count=40,
            payments_count=100,
            normal_alert_rate=0.01,
            normal_volume=100.0,
            mix_jsd=0.1,
            top_10_accounts_alerts=20,
            invalid_count=30,
            duplicate_count=0,
            total_raw_count=100,
            current_lag=10.0,
            normal_lag=10.0,
            error_count=10,
            normal_error_count=10.0,
            dbt_failed=0,
            release_recent=0,
            missing_signal=0,
            alerts_removed=0.0,
            source_failures={},
        )
    )
    inc = IncidentRecord(
        incident_id=uuid4(),
        opened_at=t0,
        closed_at=None,
        trigger="invalid_rate",
        verdict="pipeline_fault_and_possible_attack",
        stage="final",
        confidence=0.9,
        reasons=("invalid_rate", "top_account_share"),
    )
    files = {
        "adapters/payments.yml": Path("adapters/payments.yml").read_text(encoding="utf-8"),
        "config/scoring.yml": Path("config/scoring.yml").read_text(encoding="utf-8"),
    }

    # H3 renamed field
    ctx_h3 = RepairContext(
        incident=inc,
        evidence=ev,
        active_model_version="xgb-hi-small-v1.0",
        observed_alias_pair=("pay_currency", "currency_paid"),
    )
    prop_h3 = propose_repair(ctx_h3, files)
    assert prop_h3 is not None and prop_h3.template == "H3"
    ok, _ = validate_repair_proposal(prop_h3)
    assert ok is True

    # Must refuse pure attack
    inc_atk = IncidentRecord(
        incident_id=uuid4(),
        opened_at=t0,
        closed_at=None,
        trigger="drift",
        verdict="attack",
        stage="final",
        confidence=0.9,
        reasons=("alert_rate_ratio", "top_account_share"),
    )
    assert (
        propose_repair(
            RepairContext(incident=inc_atk, evidence=ev, active_model_version="v1"), files
        )
        is None
    )

    # Must reject forbidden workflow edit or alert_limit edit
    bad_prop = RepairProposal(
        repair_id=uuid4(),
        incident_id=inc.incident_id,
        template="H1",
        target_path=".github/workflows/ci.yml",
        diff_summary="bad",
        file_changes={".github/workflows/ci.yml": "broken"},
    )
    ok_bad, _ = validate_repair_proposal(bad_prop)
    assert ok_bad is False
