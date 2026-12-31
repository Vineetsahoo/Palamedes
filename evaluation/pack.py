"""Replay pack schema, export, and deterministic verification (Stage 9.4 & 16.1, F20)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from injector.core import calm_alert_pairs
from injector.mixed import inject_incident
from palamedes.concentration import count_alerts_touching_top_accounts, second_look
from palamedes.decide import decide
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.schema import AdapterConfig, validate_and_adapt_event


@dataclass(frozen=True)
class ReplayPack:
    """Self-contained recipe folder reproducing an incident without sharing raw dataset rows."""

    pack_id: str
    incident_type: str
    severity: str
    seed: int
    started_at: str
    duration_minutes: int
    model_version: str
    expected_verdict: str
    has_attack: bool
    fault_variant: str = "P4"
    attack_variant: str = "A1"
    release_variant: str = "D1"


def save_replay_pack(pack: ReplayPack, packs_root: Path) -> Path:
    """Write a replay pack directory under packs/<pack_id>/pack.json."""
    pack_dir = packs_root / pack.pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    out_file = pack_dir / "pack.json"
    out_file.write_text(json.dumps(asdict(pack), indent=2), encoding="utf-8")
    return out_file


def load_replay_pack(pack_dir: Path) -> ReplayPack:
    """Load a replay pack from packs/<pack_id>/pack.json."""
    raw = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
    return ReplayPack(
        pack_id=str(raw["pack_id"]),
        incident_type=str(raw["incident_type"]),
        severity=str(raw["severity"]),
        seed=int(raw["seed"]),
        started_at=str(raw["started_at"]),
        duration_minutes=int(raw["duration_minutes"]),
        model_version=str(raw["model_version"]),
        expected_verdict=str(raw["expected_verdict"]),
        has_attack=bool(raw["has_attack"]),
        fault_variant=str(raw.get("fault_variant", "P4")),
        attack_variant=str(raw.get("attack_variant", "A1")),
        release_variant=str(raw.get("release_variant", "D1")),
    )


def evaluate_pack_offline(
    pack: ReplayPack,
    adapter: AdapterConfig,
    alert_limit: float = 0.72,
    ignore_accounts: frozenset[str] = frozenset(),
    drop_invalid_rows: bool = False,
) -> dict[str, Any]:
    """Deterministically replay one pack through the core library and return verdict & metrics."""
    started = datetime.fromisoformat(pack.started_at)
    batch = inject_incident(
        incident_type=pack.incident_type,
        severity=pack.severity,
        seed=pack.seed,
        started_at=started,
        duration_minutes=pack.duration_minutes,
        fault_variant=pack.fault_variant,
        attack_variant=pack.attack_variant,
        release_variant=pack.release_variant,
        log_path=None,
    )

    events_in = len(batch.events)
    valid_events = []
    invalid_count = 0
    duplicate_count = 0
    seen_ids: set[str] = set()
    seen_fps: set[str] = set()

    for raw in batch.events:
        res = validate_and_adapt_event(raw, adapter, started)
        if res.rejected is not None:
            invalid_count += 1
            continue
        assert res.event is not None
        eid = str(res.event.event_id)
        is_dup = eid in seen_ids
        if not is_dup and adapter.content_dedup_enabled:
            fp = res.event.content_fingerprint()
            if fp in seen_fps:
                is_dup = True
            else:
                seen_fps.add(fp)
        if is_dup:
            duplicate_count += 1
            continue
        seen_ids.add(eid)
        valid_events.append(res.event)

    events_out = len(valid_events) + (
        invalid_count + duplicate_count if not drop_invalid_rows else 0
    )

    # Deterministic scoring simulation matching causal pattern signatures + alert_limit sensitivity
    normal_alerts = max(1, int(0.012 * max(len(valid_events), 100)))
    alert_accounts: list[tuple[str, str]] = []
    kept_accounts: list[tuple[str, str]] = []  # the older version raises these too
    attack_detected = 0
    attack_total = len(batch.attack_event_ids)

    for ev in valid_events:
        if ev.from_account in ignore_accounts or ev.to_account in ignore_accounts:
            continue
        is_atk = str(ev.event_id) in batch.attack_event_ids
        # Higher alert_limit suppresses detection; wrong-unit multiplier spikes score
        base_score = 0.88 if is_atk else (0.81 if float(ev.amount_paid) > 100_000.0 else 0.12)
        older_version_alerts = base_score >= alert_limit
        if batch.service_controls.get("bad_model_alert_multiplier"):
            base_score = max(base_score, 0.78)
        if batch.service_controls.get("alert_limit_override"):
            eff_limit = float(batch.service_controls["alert_limit_override"])
        else:
            eff_limit = alert_limit

        if base_score >= eff_limit:
            alert_accounts.append((ev.from_account, ev.to_account))
            if older_version_alerts:
                kept_accounts.append((ev.from_account, ev.to_account))
            if is_atk:
                attack_detected += 1

    total_alerts = len(alert_accounts)
    false_alerts = max(0, total_alerts - attack_detected)
    attack_recall = (attack_detected / attack_total) if attack_total > 0 else 1.0

    lag_ratio = float(batch.service_controls.get("lag_ratio_override", 1.0))
    dbt_failed = int(batch.service_controls.get("dbt_failed", 0))
    missing_signal = (
        int(batch.service_controls["missing_signal"])
        if "missing_signal" in batch.service_controls
        else 0
    )
    alerts_removed = (
        float(batch.service_controls["alerts_removed"])
        if "alerts_removed" in batch.service_controls
        else 0.0
    )
    release_recent = 1 if batch.release_events else 0

    normal_rate = 0.012
    normal_vol = 600.0

    signals = RawWindowSignals(
        window_start=started,
        window_end=started + timedelta(hours=1),
        score_jsd=0.22 if total_alerts > normal_alerts * 2 else 0.02,
        alerts_count=total_alerts,
        payments_count=max(len(valid_events), 1),
        normal_alert_rate=normal_rate,
        normal_volume=normal_vol,
        mix_jsd=0.18 if invalid_count > 0 else 0.02,
        top_10_accounts_alerts=count_alerts_touching_top_accounts(alert_accounts),
        invalid_count=invalid_count,
        duplicate_count=duplicate_count,
        total_raw_count=max(events_in, 1),
        current_lag=lag_ratio * 10.0,
        normal_lag=10.0,
        error_count=10,
        normal_error_count=10.0,
        dbt_failed=dbt_failed,
        release_recent=release_recent,
        missing_signal=missing_signal,
        alerts_removed=alerts_removed,
        source_failures={},
        second_look=second_look(kept_accounts, calm_alert_pairs(pack.seed, started))
        if release_recent
        else None,
    )
    evidence = build_evidence_record(signals)
    verdict, reasons = decide(evidence)

    return {
        "pack_id": pack.pack_id,
        "verdict": verdict,
        "expected": pack.expected_verdict,
        "reasons": list(reasons),
        "false_alerts": false_alerts,
        "normal_alerts": normal_alerts,
        "attack_recall": attack_recall,
        "events_in": events_in,
        "events_out": events_out,
    }
