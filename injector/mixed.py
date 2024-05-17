"""Mixed incident recipes M1 (Fault+Attack), M2 (Rush+Attack), M3 (Release+Attack) & unified CLI."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import numpy as np

from injector.attacks import generate_attack_events
from injector.core import (
    InjectedBatch,
    TruthInjectionRecord,
    build_background_stream,
    make_event_uuid,
    write_injector_log,
)
from injector.faults import apply_fault_recipe
from injector.releases import generate_release_recipe
from injector.rushes import generate_rush_events


def inject_incident(
    incident_type: str,
    severity: str = "medium",
    seed: int = 7,
    started_at: datetime | None = None,
    duration_minutes: int = 60,
    fault_variant: str = "P4",
    attack_variant: str = "A1",
    release_variant: str = "D1",
    log_path: Path | None = Path("logs/injector.jsonl"),
) -> InjectedBatch:
    """Create any V1 or V2 incident deterministically with a hidden truth record."""
    rng = np.random.default_rng(seed)
    start_dt = started_at or datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    end_dt = start_dt + timedelta(minutes=duration_minutes)

    events = build_background_stream(
        rng, start_dt, duration_minutes=duration_minutes, events_per_minute=10
    )
    release_events: list[dict[str, object]] = []
    controls: dict[str, object] = {}
    attack_ids: set[str] = set()
    params: dict[str, object] = {}

    if incident_type in ("A1", "A2", "A3", "A4"):
        cause = "attack"
        atk_evs, atk_ids, atk_params = generate_attack_events(
            incident_type, severity, rng, start_dt, duration_minutes
        )
        events.extend(atk_evs)
        attack_ids.update(atk_ids)
        params.update(atk_params)

    elif incident_type in ("R1", "R2", "R3"):
        cause = "rush"
        rush_evs, rush_params = generate_rush_events(
            incident_type, severity, rng, start_dt, duration_minutes, base_count=len(events)
        )
        events.extend(rush_evs)
        params.update(rush_params)

    elif incident_type in ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"):
        cause = "fault"
        events, f_ctrl, f_params = apply_fault_recipe(incident_type, severity, events, rng)
        controls.update(f_ctrl)
        params.update(f_params)

    elif incident_type in ("D1", "D2", "D3", "D4"):
        cause = "release"
        rels, r_ctrl, r_params = generate_release_recipe(incident_type, severity, rng, start_dt)
        release_events.extend(rels)
        controls.update(r_ctrl)
        params.update(r_params)
        if incident_type == "D4":  # Innocent release runs alongside a real attack
            atk_evs, atk_ids, atk_params = generate_attack_events(
                attack_variant, severity, rng, start_dt, duration_minutes
            )
            events.extend(atk_evs)
            attack_ids.update(atk_ids)
            params.update(atk_params)

    elif incident_type == "M1":  # Fault during attack (default P4 + A1)
        cause = "mixed"
        atk_evs, atk_ids, atk_params = generate_attack_events(
            attack_variant, severity, rng, start_dt, duration_minutes
        )
        events.extend(atk_evs)
        attack_ids.update(atk_ids)
        events, f_ctrl, f_params = apply_fault_recipe(fault_variant, severity, events, rng)
        controls.update(f_ctrl)
        params.update({"attack": attack_variant, "fault": fault_variant, **atk_params, **f_params})

    elif incident_type == "M2":  # Rush during attack
        cause = "mixed"
        atk_evs, atk_ids, atk_params = generate_attack_events(
            attack_variant, severity, rng, start_dt, duration_minutes
        )
        rush_evs, rush_params = generate_rush_events(
            "R1", severity, rng, start_dt, duration_minutes, base_count=len(events)
        )
        events.extend(atk_evs)
        events.extend(rush_evs)
        attack_ids.update(atk_ids)
        params.update({"attack": attack_variant, "rush": "R1", **atk_params, **rush_params})

    elif incident_type == "M3":  # Release during attack
        cause = "mixed"
        atk_evs, atk_ids, atk_params = generate_attack_events(
            attack_variant, severity, rng, start_dt, duration_minutes
        )
        events.extend(atk_evs)
        attack_ids.update(atk_ids)
        rels, r_ctrl, r_params = generate_release_recipe(release_variant, severity, rng, start_dt)
        release_events.extend(rels)
        controls.update(r_ctrl)
        params.update(
            {"attack": attack_variant, "release": release_variant, **atk_params, **r_params}
        )
    else:
        raise ValueError(f"Unsupported incident type: {incident_type}")

    events.sort(key=lambda item: str(item["event_time"]))
    truth = TruthInjectionRecord(
        injection_id=UUID(make_event_uuid(rng)),
        cause=cause,
        variant=incident_type,
        severity=severity,
        started_at=start_dt,
        ended_at=end_dt,
        seed=seed,
        params=params,
    )
    if log_path is not None:
        write_injector_log(log_path, truth)

    return InjectedBatch(
        truth=truth,
        events=events,
        release_events=release_events,
        service_controls=controls,
        attack_event_ids=frozenset(attack_ids),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Inject a deterministic Palamedes incident")
    parser.add_argument("--type", required=True, dest="incident_type")
    parser.add_argument("--level", default="medium", choices=["easy", "medium", "hard"])
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    batch = inject_incident(args.incident_type, severity=args.level, seed=args.seed)
    print(
        f"Injected {batch.truth.variant} ({batch.truth.severity}) "
        f"seed={batch.truth.seed} events={len(batch.events)} "
        f"injection_id={batch.truth.injection_id}"
    )


if __name__ == "__main__":
    main()
