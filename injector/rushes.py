"""Sales rush recipes R1 (Even growth), R2 (One format), R3 (Payday)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np

from injector.core import make_normal_event

RUSH_MULTIPLIER: dict[str, int] = {"easy": 4, "medium": 3, "hard": 2}


def generate_rush_events(
    variant: str,
    severity: str,
    rng: np.random.Generator,
    started_at: datetime,
    duration_minutes: int = 60,
    base_count: int = 300,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Create normal-pattern traffic surges R1-R3 (R3 mimics fan-out via payroll)."""
    mult = RUSH_MULTIPLIER.get(severity, 3)
    extra_count = base_count * (mult - 1)
    events: list[dict[str, object]] = []

    employers = [f"EMP{int(rng.integers(100000, 999999))}" for _ in range(5)]
    employees = [
        f"{int(rng.integers(200000000, 699999999))}" for _ in range(max(40, extra_count // 2))
    ]

    for i in range(extra_count):
        ts = started_at + timedelta(seconds=int((i / max(extra_count, 1)) * duration_minutes * 60))
        if variant == "R1":  # Even growth
            events.append(make_normal_event(rng, ts))
        elif variant == "R2":  # Growth mostly in one payment format
            events.append(make_normal_event(rng, ts, pay_format="Credit Card"))
        elif variant == "R3":  # Payday: many small payments from few employers to many people
            emp = employers[i % len(employers)]
            person = employees[i % len(employees)]
            amt = Decimal(f"{float(rng.uniform(450.0, 2200.0)):.2f}")
            events.append(
                make_normal_event(
                    rng,
                    ts,
                    from_account=emp,
                    to_account=person,
                    amount=amt,
                    pay_format="ACH",
                    pay_currency="US Dollar",
                )
            )
        else:
            raise ValueError(f"Unknown rush variant: {variant}")

    return events, {"multiplier": mult, "extra_events": extra_count}
