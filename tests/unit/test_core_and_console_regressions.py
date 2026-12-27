"""Regression tests for repair path safety, incident closing, amounts, and the console store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
import pytest
from fastapi.testclient import TestClient

from console.app import create_app
from console.store import _REPAIR_DIFF_SPEC, PalamedesConsoleStore
from evaluation.pack import ReplayPack, evaluate_pack_offline
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.incidents import IncidentTracker
from palamedes.repair import is_allowed_repair_path
from palamedes.schema import AdapterConfig, EvidenceRecord, validate_and_adapt_event

T0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
LIVE_ID = "33333333-3333-3333-3333-333333333333"


def _evidence(start: datetime, invalid: int = 0) -> EvidenceRecord:
    return build_evidence_record(
        RawWindowSignals(
            window_start=start,
            window_end=start + timedelta(hours=1),
            score_jsd=0.01,
            alerts_count=5,
            payments_count=500,
            normal_alert_rate=0.012,
            normal_volume=500.0,
            mix_jsd=0.01,
            top_10_accounts_alerts=0,
            invalid_count=invalid,
            duplicate_count=0,
            total_raw_count=500,
            current_lag=1.0,
            normal_lag=1.0,
            error_count=1,
            normal_error_count=1.0,
            dbt_failed=0,
            release_recent=0,
            missing_signal=0,
            alerts_removed=None,
            source_failures={},
        )
    )


@pytest.mark.parametrize(
    "path",
    [
        "../adapters/payments.yml",
        "../../config/scoring.yml",
        "/adapters/payments.yml",
        "adapters/../services/x.py",
        "..\\adapters\\payments.yml",
        ".github/workflows/ci.yml",
    ],
)
def test_repair_path_guard_rejects_escapes(path: str) -> None:
    assert not is_allowed_repair_path(path)


def test_repair_path_guard_accepts_repo_relative_paths() -> None:
    assert is_allowed_repair_path("adapters/payments.yml")
    assert is_allowed_repair_path("./config/scoring.yml")


def test_calm_windows_close_a_fault_without_losing_its_cause() -> None:
    tracker = IncidentTracker(calm_windows_to_close=2)
    results = [
        tracker.process_window(
            _evidence(T0 + timedelta(hours=i), invalid=invalid),
            drift_alarm=False,
            alert_count=5,
            normal_alert_count=6.0,
        )
        for i, invalid in enumerate((100, 0, 0))
    ]
    assert [r.verdict for r in results if r] == ["pipeline_fault"] * 3
    assert results[1] is not None and results[1].closed_at is None
    assert results[2] is not None and results[2].closed_at is not None


def test_amount_too_large_for_the_warehouse_is_rejected() -> None:
    raw: dict[str, object] = {
        "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
        "schema_version": 1,
        "event_time": "2022-09-06T10:14:00Z",
        "from_bank": "070",
        "from_account": "1",
        "to_bank": "1124",
        "to_account": "2",
        "amount_paid": "1e30",
        "pay_currency": "Euro",
        "amount_received": "5.00",
        "receiving_currency": "Euro",
        "pay_format": "Wire",
    }
    result = validate_and_adapt_event(raw, AdapterConfig(), T0)
    assert result.rejected is not None
    assert result.rejected.reason == "invalid_amount"


class _LiveCursor:
    """Returns one live incident whose stored verdict the console must not recompute."""

    def __init__(self, fail: bool) -> None:
        self.fail = fail
        self.rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, _params: tuple[Any, ...] = ()) -> None:
        if self.fail:
            raise psycopg.errors.UndefinedTable("relation does not exist")
        self.rows = []
        if "FROM ops.incidents" in sql:
            reasons, steps = ["alert_rate_ratio"], ["scorer"]
            self.rows = [
                (LIVE_ID, T0, None, "drift", "attack", "final", reasons, steps, None, None, T0, {})
            ]

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.rows[0] if self.rows else None


class _LiveConn:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def cursor(self) -> _LiveCursor:
        return _LiveCursor(self.fail)

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None


def test_console_shows_the_stored_verdict(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(PalamedesConsoleStore, "_connect_pg", lambda _self: _LiveConn())
    view = PalamedesConsoleStore(repo_root=tmp_path).incidents[LIVE_ID]
    assert view.verdict == "attack"
    assert view.priority == "P1"


def test_console_picks_up_incidents_opened_after_startup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = TestClient(create_app(repo_root=tmp_path))
    assert client.get(f"/incidents/{LIVE_ID}").status_code == 404
    monkeypatch.setattr(PalamedesConsoleStore, "_connect_pg", lambda _self: _LiveConn())
    client.app.state.store.database_url = "postgresql://test"  # type: ignore[attr-defined]
    client.app.state.store.next_sync_at = 0.0  # type: ignore[attr-defined]
    assert client.get(f"/incidents/{LIVE_ID}").status_code == 200


def test_console_actions_survive_database_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(PalamedesConsoleStore, "_connect_pg", lambda _self: _LiveConn(fail=True))
    client = TestClient(create_app(repo_root=tmp_path))
    base = "/api/incidents/inc-m1-seed7"
    assert client.post(f"{base}/feedback", json={"feedback": "right"}).status_code == 200
    assert client.post(f"{base}/accept", json={"accepted_by": "You"}).status_code == 200
    assert client.post(f"{base}/close").status_code == 200


@pytest.mark.parametrize("body", [{"incident_type": "Z9"}, {"severity": "extreme"}, {"seed": -1}])
def test_simulate_rejects_bad_input_with_422(body: dict[str, object], tmp_path: Path) -> None:
    client = TestClient(create_app(repo_root=tmp_path), raise_server_exceptions=False)
    assert client.post("/api/simulate", json=body).status_code == 422


def test_export_pack_uses_the_incident_recipe_or_refuses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(PalamedesConsoleStore, "_connect_pg", lambda _self: _LiveConn())
    client = TestClient(create_app(repo_root=tmp_path))
    assert client.post("/api/incidents/inc-d1-release/export-pack").status_code == 200
    pack = (tmp_path / "packs" / "inc-d1-release" / "pack.json").read_text(encoding="utf-8")
    assert '"D1"' in pack
    # A live incident has no injector recipe, so inventing an M1 pack would be false evidence.
    assert client.post(f"/api/incidents/{LIVE_ID}/export-pack").status_code == 409


def test_repair_preview_names_the_real_template_target() -> None:
    assert _REPAIR_DIFF_SPEC["H5"][0] == "adapters/payments.yml"


def test_repair_page_describes_its_own_template(tmp_path: Path) -> None:
    client = TestClient(create_app(repo_root=tmp_path))
    sim = client.post("/api/simulate", json={"incident_type": "P3"}).json()
    page = client.get(sim["repair_url"]).text
    assert "Template H5: Enable content deduplication" in page
    assert "Read the renamed field" not in page

    script = client.get("/incidents/inc-m1-seed7/repair").text.split("<script nonce=")[1]
    assert "&#34;" not in script


def test_replay_pack_window_crosses_midnight() -> None:
    pack = ReplayPack(
        pack_id="late",
        incident_type="M1",
        severity="medium",
        seed=7,
        started_at="2022-09-06T23:30:00Z",
        duration_minutes=60,
        model_version="xgb-hi-small-v1.0",
        has_attack=True,
        expected_verdict="pipeline_fault_and_possible_attack",
    )
    windows: list[RawWindowSignals] = []

    def _capture(signals: RawWindowSignals) -> EvidenceRecord:
        windows.append(signals)
        return build_evidence_record(signals)

    with patch("evaluation.pack.build_evidence_record", side_effect=_capture):
        evaluate_pack_offline(pack, AdapterConfig())
    assert windows[0].window_end - windows[0].window_start == timedelta(hours=1)


def test_crashed_dbt_run_is_not_reported_as_zero_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from dags.palamedes_elt_dag import run_dbt_and_store_results

    # dbt crashed before writing results, so the file on disk is the previous clean run.
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "run_results.json").write_text('{"results": []}', encoding="utf-8")
    monkeypatch.setattr("dags.palamedes_elt_dag.DBT_PROJECT_DIR", tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with patch("subprocess.run") as run:
        run.return_value.returncode = 2
        record = run_dbt_and_store_results(run_id="dbt-crash")
    assert record["failed_count"] == 1
