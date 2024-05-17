"""Pipeline fault recipes P1 through P8."""

from __future__ import annotations

from datetime import UTC, timedelta
from decimal import Decimal

import numpy as np

FAULT_SHARE: dict[str, float] = {"easy": 0.45, "medium": 0.25, "hard": 0.10}


def apply_fault_recipe(
    variant: str,
    severity: str,
    events: list[dict[str, object]],
    rng: np.random.Generator,
) -> tuple[list[dict[str, object]], dict[str, object], dict[str, object]]:
    """Mutate an event stream or emit fault control flags for P1-P8."""
    share = FAULT_SHARE.get(severity, 0.25)
    mutated = [dict(ev) for ev in events]
    controls: dict[str, object] = {}
    affected = 0

    if variant == "P1":  # Empty currency
        for ev in mutated:
            if rng.random() < share:
                ev["pay_currency"] = ""
                affected += 1
    elif variant == "P2":  # Wrong unit (multiply amounts by 100)
        for ev in mutated:
            if rng.random() < share:
                amt = Decimal(str(ev["amount_paid"])) * Decimal(100)
                ev["amount_paid"] = f"{amt:.2f}"
                affected += 1
    elif variant == "P3":  # Duplicates (same or new event_id)
        extras: list[dict[str, object]] = []
        for ev in mutated:
            if rng.random() < share:
                dup = dict(ev)
                extras.append(dup)
                affected += 1
        mutated.extend(extras)
    elif variant == "P4":  # Renamed field: pay_currency becomes currency_paid
        for ev in mutated:
            if rng.random() < share and "pay_currency" in ev:
                ev["currency_paid"] = ev.pop("pay_currency")
                affected += 1
    elif variant == "P5":  # Late data: delay events by several hours
        delay_hours = {"easy": 6, "medium": 4, "hard": 2}.get(severity, 4)
        for ev in mutated:
            if rng.random() < share:
                ts_str = str(ev["event_time"]).replace("Z", "+00:00")
                from datetime import datetime

                dt = datetime.fromisoformat(ts_str) + timedelta(hours=delay_hours)
                ev["event_time"] = dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
                affected += 1
        controls["late_delay_hours"] = delay_hours
    elif variant == "P6":  # Stale features
        controls["stale_features"] = True
        affected = len(mutated)
    elif variant == "P7":  # Slow consumer (lag builds)
        lag_ratio = {"easy": 8.0, "medium": 5.0, "hard": 3.5}.get(severity, 5.0)
        controls["lag_ratio_override"] = lag_ratio
        affected = len(mutated)
    elif variant == "P8":  # Silent service (Version 2: stop log shipper/service without error)
        controls["silent_service"] = "filebeat"
        controls["missing_signal"] = 1
        affected = 1
    else:
        raise ValueError(f"Unknown fault variant: {variant}")

    return mutated, controls, {"affected_events": affected, "share": share}
