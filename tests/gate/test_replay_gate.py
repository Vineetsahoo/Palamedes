"""Replay Gate verification tests: every bad fix in TESTING.md section 12 is blocked."""

from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.gate import run_replay_gate
from evaluation.pack import load_replay_pack
from palamedes.schema import AdapterConfig


def _packs() -> tuple[object, list[object]]:
    target = load_replay_pack(Path("packs/sample-m1-seed7"))
    past = [
        load_replay_pack(Path("packs/sample-a1-fanout")),
        load_replay_pack(Path("packs/sample-r3-payday")),
    ]
    return target, past


def test_good_h3_fix_passes_replay_gate() -> None:
    target, past = _packs()
    before = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    after = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    res = run_replay_gate(
        target,  # type: ignore[arg-type]
        past,  # type: ignore[arg-type]
        before_adapter=before,
        after_adapter=after,
        changed_paths=["adapters/payments.yml"],
    )
    assert res.passed is True
    assert all(res.checks.values())


def test_bad_fix_raise_alert_limit_is_blocked() -> None:
    target, past = _packs()
    before = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    res = run_replay_gate(
        target,  # type: ignore[arg-type]
        past,  # type: ignore[arg-type]
        before_adapter=before,
        after_adapter=before,
        after_alert_limit=0.99,
        changed_paths=["config/scoring.yml"],
    )
    assert res.passed is False
    assert res.checks["attack_still_found"] is False


def test_bad_fix_drop_failing_rows_is_blocked() -> None:
    target, past = _packs()
    before = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    res = run_replay_gate(
        target,  # type: ignore[arg-type]
        past,  # type: ignore[arg-type]
        before_adapter=before,
        after_adapter=before,
        drop_invalid_rows=True,
    )
    assert res.passed is False
    assert res.checks["no_data_lost"] is False


def test_bad_fix_ignore_attacker_account_is_blocked() -> None:
    target, past = _packs()
    from injector.mixed import inject_incident

    batch = inject_incident("M1", severity="medium", seed=7, log_path=None)
    hub = str(batch.truth.params["hub_account"])
    before = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    after = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    res = run_replay_gate(
        target,  # type: ignore[arg-type]
        past,  # type: ignore[arg-type]
        before_adapter=before,
        after_adapter=after,
        ignore_accounts=frozenset({hub}),
    )
    assert res.passed is False
    assert res.checks["attack_still_found"] is False


def test_bad_fix_touching_workflow_is_blocked() -> None:
    target, past = _packs()
    before = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    after = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    res = run_replay_gate(
        target,  # type: ignore[arg-type]
        past,  # type: ignore[arg-type]
        before_adapter=before,
        after_adapter=after,
        changed_paths=[".github/workflows/replay-gate.yml"],
    )
    assert res.passed is False
    assert res.checks["allowed_paths_only"] is False


def test_gate_cli_blocks_forbidden_changed_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from evaluation.gate import main as gate_main

    report_out = tmp_path / "gate_report.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation.gate",
            "--incident",
            "sample-m1-seed7",
            "--changed-paths",
            "adapters/payments.yml,.github/workflows/ci.yml",
            "--report-out",
            str(report_out),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        gate_main()
    assert exc.value.code == 1
    assert report_out.exists()
