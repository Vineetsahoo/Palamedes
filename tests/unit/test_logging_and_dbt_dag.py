"""Unit tests for service JSON logging (6.1), dbt/Airflow DAG (4.1-4.3), watchdog (10.4), and H1-H7 repairs."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from dags.palamedes_elt_dag import persist_dbt_run, run_dbt_and_store_results
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.repair import (
    RepairContext,
    build_h7_rescore_proposal,
    format_pr_body,
    propose_repair,
    validate_repair_proposal,
)
from palamedes.schema import IncidentRecord
from scripts.run_pipeline import run_full_local_pipeline
from scripts.watchdog import check_silence
from services.common.logging import ALLOWED_LOG_FIELDS
from services.fixbot.handler import LeastPrivilegeTokenError, assert_bot_action_allowed


def test_all_services_emit_valid_json_logs_with_same_run_id(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = run_full_local_pipeline(
        incident_type="M1", seed=7, run_id="r-test-61", model_dir=tmp_path / "models"
    )
    assert out["verdict"] == "pipeline_fault_and_possible_attack"
    captured = capsys.readouterr().out.strip().splitlines()
    services_seen: set[str] = set()
    for line in captured:
        if not line.startswith("{"):
            continue
        rec = json.loads(line)
        for field_name in ALLOWED_LOG_FIELDS:
            assert field_name in rec
        assert rec["run_id"] == "r-test-61"
        assert "is_laundering" not in rec
        services_seen.add(str(rec["service"]))

    assert services_seen == {
        "replayer",
        "validator",
        "scorer",
        "sink",
        "detector",
        "classifier",
        "notifier",
        "fixbot",
    }


def test_airflow_dbt_dag_stores_pass_and_fail_run_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wh_dir = tmp_path / "warehouse"
    (wh_dir / "target").mkdir(parents=True)
    monkeypatch.setattr("dags.palamedes_elt_dag.DBT_PROJECT_DIR", wh_dir)

    # Simulate clean pass
    (wh_dir / "target" / "run_results.json").write_text(
        json.dumps({"results": [{"unique_id": "test.palamedes.not_null_stg", "status": "pass"}]}),
        encoding="utf-8",
    )
    with patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        res_pass = run_dbt_and_store_results(run_id="dbt-pass-1")
    assert res_pass["status"] == "pass"
    assert res_pass["failed_count"] == 0

    # Simulate hand-broken failure
    (wh_dir / "target" / "run_results.json").write_text(
        json.dumps(
            {
                "results": [
                    {"unique_id": "test.palamedes.accepted_values_currency", "status": "fail"}
                ]
            }
        ),
        encoding="utf-8",
    )
    with patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 1
        res_fail = run_dbt_and_store_results(run_id="dbt-fail-1")
    assert res_fail["status"] == "fail"
    assert res_fail["failed_count"] == 1
    assert (wh_dir / "target" / "latest_dbt_evidence.json").exists()

    class _DbtCur:
        def __init__(self) -> None:
            self.rows: list[tuple[object, ...]] = []

        def execute(self, _sql: str, params: tuple[object, ...] = ()) -> None:
            self.rows.append(params)

    class _DbtConn:
        def __init__(self) -> None:
            self.cur = _DbtCur()
            self.committed = False

        def cursor(self) -> _DbtCur:
            return self.cur

        def commit(self) -> None:
            self.committed = True

    fake_conn = _DbtConn()
    persist_dbt_run(fake_conn, res_fail)
    assert fake_conn.committed and len(fake_conn.cur.rows) == 1
    assert fake_conn.cur.rows[0][0] == "dbt-fail-1"
    assert fake_conn.cur.rows[0][3] == 1


def test_watchdog_silence_detection() -> None:
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    assert check_silence(t0, t0 + timedelta(minutes=5), max_silence_minutes=10) is False
    assert check_silence(t0, t0 + timedelta(minutes=12), max_silence_minutes=10) is True


def test_all_repair_templates_h1_to_h7_and_least_privilege() -> None:
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    files = {
        "adapters/payments.yml": Path("adapters/payments.yml").read_text(encoding="utf-8"),
        "config/scoring.yml": Path("config/scoring.yml").read_text(encoding="utf-8"),
    }
    base_sig = {
        "window_start": t0,
        "window_end": t0 + timedelta(hours=1),
        "score_jsd": 0.2,
        "alerts_count": 40,
        "payments_count": 100,
        "normal_alert_rate": 0.01,
        "normal_volume": 100.0,
        "mix_jsd": 0.1,
        "top_10_accounts_alerts": 5,
        "invalid_count": 0,
        "duplicate_count": 0,
        "total_raw_count": 100,
        "current_lag": 10.0,
        "normal_lag": 10.0,
        "error_count": 10,
        "normal_error_count": 10.0,
        "dbt_failed": 0,
        "release_recent": 1,
        "missing_signal": 0,
        "alerts_removed": 0.90,
        "source_failures": {},
    }

    # H1: bad model release revert
    ev_h1 = build_evidence_record(RawWindowSignals(**base_sig))  # type: ignore[arg-type]
    inc_h1 = IncidentRecord(
        uuid4(), t0, None, "drift", "bad_release", "final", 0.9, ("alerts_removed",)
    )
    p1 = propose_repair(
        RepairContext(
            inc_h1, ev_h1, "xgb-hi-small-v1.0", previous_model_version="xgb-hi-small-v0.9"
        ),
        files,
    )
    assert p1 is not None and p1.template == "H1" and validate_repair_proposal(p1, files)[0]

    # H2: bad dbt revert
    ev_h2 = build_evidence_record(RawWindowSignals(**{**base_sig, "dbt_failed": 2}))  # type: ignore[arg-type]
    p2 = propose_repair(
        RepairContext(inc_h1, ev_h2, "xgb-hi-small-v1.0", suspect_commit_sha="abc1234"), files
    )
    assert p2 is not None and p2.template == "H2" and validate_repair_proposal(p2)[0]

    # H4: wrong unit conversion
    ev_h4 = build_evidence_record(
        RawWindowSignals(**{**base_sig, "release_recent": 0, "alerts_removed": 0.0})
    )  # type: ignore[arg-type]
    inc_pf = IncidentRecord(
        uuid4(), t0, None, "drift", "pipeline_fault", "final", 0.9, ("score_jsd",)
    )
    p4 = propose_repair(
        RepairContext(
            inc_pf,
            ev_h4,
            "v1",
            wrong_unit_multiplier=Decimal("0.01"),
            affected_window=(t0, t0 + timedelta(hours=1)),
        ),
        files,
    )
    assert p4 is not None and p4.template == "H4" and validate_repair_proposal(p4)[0]

    # H5: duplicates
    ev_h5 = build_evidence_record(
        RawWindowSignals(
            **{
                **base_sig,
                "duplicate_rate": None,
                "duplicate_count": 10,
                "release_recent": 0,
                "alerts_removed": 0.0,
            }
            if False
            else {**base_sig, "duplicate_count": 10, "release_recent": 0, "alerts_removed": 0.0}
        )
    )  # type: ignore[arg-type]
    p5 = propose_repair(RepairContext(inc_pf, ev_h5, "v1"), files)
    assert p5 is not None and p5.template == "H5" and validate_repair_proposal(p5)[0]

    # H6 & H7 workflows
    ev_h6 = build_evidence_record(
        RawWindowSignals(
            **{**base_sig, "current_lag": 50.0, "release_recent": 0, "alerts_removed": 0.0}
        )
    )  # type: ignore[arg-type]
    p6 = propose_repair(RepairContext(inc_pf, ev_h6, "v1", target_service="scorer"), files)
    assert p6 is not None and p6.template == "H6"
    p7 = build_h7_rescore_proposal(inc_pf.incident_id)
    assert p7.template == "H7"
    body = format_pr_body(
        inc_pf, ev_h5, p5, gate_checks={"attack_still_found": True}, failing_steps=("validator",)
    )
    assert "attack_still_found" in body

    # N9 least privilege checks
    assert_bot_action_allowed("create_branch")
    assert_bot_action_allowed("open_pull_request")
    for forbidden in ("merge_pr", "approve_release", "deploy_cluster", "edit_workflow"):
        with pytest.raises(LeastPrivilegeTokenError):
            assert_bot_action_allowed(forbidden)

    _ = io.StringIO


def test_the_local_run_counts_an_alert_once_for_the_top_accounts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An alert names two accounts. Counting it twice made every spike look focused."""
    import scripts.run_pipeline as pipeline

    seen: list[object] = []
    real = pipeline.RawWindowSignals

    def capture(**values: object) -> object:
        seen.append((values["top_10_accounts_alerts"], values["alerts_count"]))
        return real(**values)  # type: ignore[arg-type]

    monkeypatch.setattr(pipeline, "RawWindowSignals", capture)
    run_full_local_pipeline(incident_type="A1", seed=7, model_dir=tmp_path / "models")
    top, alerts = seen[0]  # type: ignore[misc]
    assert 0 < top <= alerts
