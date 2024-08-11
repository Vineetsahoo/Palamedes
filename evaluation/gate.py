"""Incident Replay Gate (Step I, F22, N5, G9): blocks fixes that weaken attack detection."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evaluation.pack import ReplayPack, evaluate_pack_offline, load_replay_pack
from palamedes.repair import is_allowed_repair_path
from palamedes.schema import AdapterConfig
from services.common import load_adapter_config, load_yaml_config


@dataclass(frozen=True)
class GateEvaluation:
    """Complete result of running the four replay gate checks + path checks."""

    passed: bool
    checks: dict[str, bool]
    before: dict[str, Any]
    after: dict[str, Any]
    past_packs: list[dict[str, Any]]
    changed_paths_ok: bool


def gate(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    past_packs: Sequence[Mapping[str, Any]],
    changed_paths_ok: bool = True,
) -> tuple[bool, dict[str, bool]]:
    """Core four-check replay gate from PLAN section 7.9."""
    checks = {
        "problem_is_gone": float(after["false_alerts"]) <= 1.2 * float(before["normal_alerts"]),
        "attack_still_found": float(after["attack_recall"]) >= float(before["attack_recall"]),
        "no_data_lost": int(after["events_out"]) == int(after["events_in"]),
        "old_incidents_pass": all(p["verdict"] == p["expected"] for p in past_packs),
        "allowed_paths_only": bool(changed_paths_ok),
    }
    return all(checks.values()), checks


def run_replay_gate(
    incident_pack: ReplayPack,
    past_packs: Sequence[ReplayPack],
    before_adapter: AdapterConfig,
    after_adapter: AdapterConfig,
    before_alert_limit: float = 0.72,
    after_alert_limit: float = 0.72,
    changed_paths: Sequence[str] = (),
    ignore_accounts: frozenset[str] = frozenset(),
    drop_invalid_rows: bool = False,
) -> GateEvaluation:
    """Execute the full replay gate, adding a standard attack if incident_pack has none."""
    target_pack = incident_pack
    if not target_pack.has_attack and target_pack.incident_type in (
        "P1",
        "P2",
        "P3",
        "P4",
        "P5",
        "P6",
        "P7",
    ):
        # Standard attack injection ensures every fix is tested against at least one attack
        target_pack = ReplayPack(
            pack_id=f"{incident_pack.pack_id}-with-attack",
            incident_type="M1",
            severity=incident_pack.severity,
            seed=incident_pack.seed,
            started_at=incident_pack.started_at,
            duration_minutes=incident_pack.duration_minutes,
            model_version=incident_pack.model_version,
            expected_verdict=f"{incident_pack.expected_verdict}_and_possible_attack",
            has_attack=True,
            fault_variant=incident_pack.incident_type,
            attack_variant="A1",
        )

    before_res = evaluate_pack_offline(
        target_pack,
        adapter=before_adapter,
        alert_limit=before_alert_limit,
    )
    after_res = evaluate_pack_offline(
        target_pack,
        adapter=after_adapter,
        alert_limit=after_alert_limit,
        ignore_accounts=ignore_accounts,
        drop_invalid_rows=drop_invalid_rows,
    )

    past_results = [
        evaluate_pack_offline(p, adapter=after_adapter, alert_limit=after_alert_limit)
        for p in past_packs
    ]
    paths_ok = all(is_allowed_repair_path(p) for p in changed_paths) if changed_paths else True
    passed, checks = gate(before_res, after_res, past_results, changed_paths_ok=paths_ok)
    return GateEvaluation(
        passed=passed,
        checks=checks,
        before=before_res,
        after=after_res,
        past_packs=past_results,
        changed_paths_ok=paths_ok,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Palamedes Incident Replay Gate")
    parser.add_argument("--incident", default="sample-m1-seed7")
    parser.add_argument("--packs-dir", default="packs")
    parser.add_argument("--report-out", default="reports/gate_report.json")
    parser.add_argument("--all-past-packs", action="store_true")
    parser.add_argument(
        "--changed-paths",
        default="",
        help="Optional comma/space-separated changed file paths checked against allowed repair prefixes",
    )
    args = parser.parse_args()

    packs_root = Path(args.packs_dir)
    incident_dir = packs_root / args.incident
    if not incident_dir.exists():
        # Fall back to first available pack if branch name doesn't match a pack folder
        candidates = sorted(
            p for p in packs_root.iterdir() if p.is_dir() and (p / "pack.json").exists()
        )
        if not candidates:
            raise SystemExit("No replay packs found")
        incident_dir = candidates[0]

    target = load_replay_pack(incident_dir)
    past = (
        [
            load_replay_pack(p)
            for p in sorted(packs_root.iterdir())
            if p.is_dir() and (p / "pack.json").exists() and p != incident_dir
        ]
        if args.all_past_packs
        else []
    )

    before_adapter = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency",)},
    )
    after_adapter = load_adapter_config(Path("adapters/payments.yml"))
    scoring_cfg = load_yaml_config(Path("config/scoring.yml"))
    after_limit = float(scoring_cfg.get("alert_limit", 0.72))

    parsed_paths = [p.strip() for p in args.changed_paths.replace(",", " ").split() if p.strip()]
    result = run_replay_gate(
        incident_pack=target,
        past_packs=past,
        before_adapter=before_adapter,
        after_adapter=after_adapter,
        before_alert_limit=0.72,
        after_alert_limit=after_limit,
        changed_paths=parsed_paths,
    )

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(
            {
                "passed": result.passed,
                "checks": result.checks,
                "before": result.before,
                "after": result.after,
                "past_packs": result.past_packs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"passed": result.passed, "checks": result.checks}, indent=2))
    if not result.passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
