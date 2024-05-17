"""Attack recipes A1 (Fan-out), A2 (Fan-in), A3 (Cycle), A4 (Scatter-gather)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np

from injector.core import make_normal_event

SEVERITY_COUNTS: dict[str, int] = {"easy": 90, "medium": 55, "hard": 30}


def generate_attack_events(
    variant: str,
    severity: str,
    rng: np.random.Generator,
    started_at: datetime,
    duration_minutes: int = 60,
) -> tuple[list[dict[str, object]], set[str], dict[str, object]]:
    """Create laundering attack patterns A1-A4 with deterministic seeded accounts."""
    n_tx = SEVERITY_COUNTS.get(severity, 55)
    events: list[dict[str, object]] = []
    attack_ids: set[str] = set()

    hub_account = f"{int(rng.integers(800000000, 899999999))}"
    second_hub = f"{int(rng.integers(800000000, 899999999))}"
    mule_pool = [f"{int(rng.integers(700000000, 799999999))}" for _ in range(max(8, n_tx // 4))]

    for i in range(n_tx):
        ts = started_at + timedelta(seconds=int((i / max(n_tx, 1)) * duration_minutes * 60))
        amt = Decimal(f"{float(rng.uniform(4500.0, 28000.0)):.2f}")

        if variant == "A1":  # Fan-out: one account pays many new accounts
            ev = make_normal_event(
                rng,
                ts,
                from_account=hub_account,
                to_account=mule_pool[i % len(mule_pool)],
                amount=amt,
                pay_format="Wire",
            )
        elif variant == "A2":  # Fan-in: many accounts pay one account
            ev = make_normal_event(
                rng,
                ts,
                from_account=mule_pool[i % len(mule_pool)],
                to_account=hub_account,
                amount=amt,
                pay_format="Wire",
            )
        elif variant == "A3":  # Cycle: money returns to the first account through others
            ring_nodes = [hub_account] + mule_pool[:4]
            src = ring_nodes[i % len(ring_nodes)]
            dst = ring_nodes[(i + 1) % len(ring_nodes)]
            ev = make_normal_event(
                rng, ts, from_account=src, to_account=dst, amount=amt, pay_format="ACH"
            )
        elif variant == "A4":  # Scatter-gather: split through middle accounts, then collected
            mid = mule_pool[i % len(mule_pool)]
            if i % 2 == 0:
                ev = make_normal_event(
                    rng, ts, from_account=hub_account, to_account=mid, amount=amt, pay_format="Wire"
                )
            else:
                ev = make_normal_event(
                    rng, ts, from_account=mid, to_account=second_hub, amount=amt, pay_format="Wire"
                )
        else:
            raise ValueError(f"Unknown attack variant: {variant}")

        events.append(ev)
        attack_ids.add(str(ev["event_id"]))

    return events, attack_ids, {"hub_account": hub_account, "attack_tx_count": n_tx}
