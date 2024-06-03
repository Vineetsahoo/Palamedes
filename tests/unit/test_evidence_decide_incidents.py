"""Unit tests for evidence missingness, decision safety invariant G6, and incident grouping."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from palamedes.decide import MultinomialCauseClassifier, decide
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.incidents import IncidentTracker
from palamedes.schema import EvidenceRecord
from palamedes.summary import summarize_incident_plain_language


def _base_signals(t0: datetime, **overrides: object) -> RawWindowSignals:
    defaults: dict[str, object] = {
        "window_start": t0,
        "window_end": t0 + timedelta(hours=1),
        "score_jsd": 0.02,
        "alerts_count": 10,
        "payments_count": 1000,
        "normal_alert_rate": 0.01,
        "normal_volume": 1000.0,
        "mix_jsd": 0.01,
        "top_10_accounts_alerts": 1,
        "invalid_count": 0,
        "duplicate_count": 0,
        "total_raw_count": 1000,
        "current_lag": 10.0,
        "normal_lag": 10.0,
        "error_count": 10,
        "normal_error_count": 10.0,
        "dbt_failed": 0,
        "release_recent": 0,
        "missing_signal": 0,
        "alerts_removed": 0.0,
        "source_failures": {},
    }
    defaults.update(overrides)
    return RawWindowSignals(**defaults)  # type: ignore[arg-type]


def test_missing_fields_stay_none_with_reasons() -> None:
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    ev = build_evidence_record(
        _base_signals(
            t0,
            error_count=None,
            dbt_failed=None,
            score_jsd=None,
            source_failures={"error_ratio": "elasticsearch_down"},
        )
    )
    assert ev.error_ratio is None
    assert ev.dbt_failed is None
    assert ev.score_jsd is None
    assert ev.unavailable["error_ratio"] == "elasticsearch_down"
    verdict, _ = decide(ev)
    assert verdict == "undetermined"

    # Test each nullable field set to None one at a time in decide()
    for field_name in (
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
        "missing_signal",
        "alerts_removed",
    ):
        patched = EvidenceRecord(**{**ev.__dict__, field_name: None})
        v, _ = decide(patched)
        assert isinstance(v, str)


def test_fault_never_hides_possible_attack() -> None:
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    ev = build_evidence_record(
        _base_signals(
            t0,
            invalid_count=300,
            alerts_count=100,
            top_10_accounts_alerts=45,
        )
    )
    verdict, reasons = decide(ev)
    assert verdict == "pipeline_fault_and_possible_attack"
    assert "invalid_rate" in reasons
    assert "top_account_share" in reasons

    # Also test trained classifier safety wrapper
    clf = MultinomialCauseClassifier()
    pred, _, _ = clf.predict(ev)
    assert "possible_attack" in pred


def test_two_hour_incident_opens_once_and_updates_to_final() -> None:
    t0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    tracker = IncidentTracker(calm_windows_to_close=2)

    ev1 = build_evidence_record(
        _base_signals(t0, invalid_count=200, alerts_count=80, top_10_accounts_alerts=5)
    )
    inc1 = tracker.process_window(
        ev1, drift_alarm=True, alert_count=80, normal_alert_count=10.0, dbt_ready=False
    )
    assert inc1 is not None and inc1.stage == "preliminary"

    ev2 = build_evidence_record(
        _base_signals(t0 + timedelta(hours=1), invalid_count=200, dbt_failed=2)
    )
    inc2 = tracker.process_window(
        ev2, drift_alarm=True, alert_count=80, normal_alert_count=10.0, dbt_ready=True
    )
    assert inc2 is not None
    assert inc2.incident_id == inc1.incident_id
    assert inc2.stage == "final"
    assert "dbt_failed" in inc2.reasons

    summary = summarize_incident_plain_language(inc2, ev2)
    assert "pipeline fault" in summary.lower()
