"""Release recipes D1 (Bad model), D2 (Bad dbt change), D3 (Bad setting), D4 (Innocent release)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import numpy as np


def generate_release_recipe(
    variant: str,
    severity: str,
    rng: np.random.Generator,
    started_at: datetime,
) -> tuple[list[dict[str, object]], dict[str, object], dict[str, object]]:
    """Produce simulated ops.releases rows and service controls for D1-D4."""
    rel_time = started_at - timedelta(minutes=15)
    sha = f"{int(rng.integers(1000000, 9999999)):07x}"
    controls: dict[str, object] = {}

    if variant == "D1":  # Bad model trained on damaged data
        part, old_v, new_v = "model", "xgb-hi-small-v1.0", "xgb-damaged-v1.1"
        controls["bad_model_alert_multiplier"] = {"easy": 5.0, "medium": 3.5, "hard": 2.5}.get(
            severity, 3.5
        )
        controls["alerts_removed"] = 0.92
    elif variant == "D2":  # Bad dbt change dropping rows in join
        part, old_v, new_v = "dbt", "dbt-v1.0", "dbt-broken-join-v1.1"
        controls["dbt_failed"] = 2
        controls["alerts_removed"] = 0.88
    elif variant == "D3":  # Bad setting (alert limit lowered or window shrunk)
        part, old_v, new_v = "config", "alert_limit=0.72", "alert_limit=0.25"
        controls["alert_limit_override"] = 0.25
        controls["alerts_removed"] = 0.95
    elif variant == "D4":  # Innocent release at the same time as an attack (trap!)
        part, old_v, new_v = "service", "console-v1.0", "console-v1.0.1"
        controls["alerts_removed"] = 0.05
    else:
        raise ValueError(f"Unknown release variant: {variant}")

    release_row = {
        "release_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{variant}-{sha}")),
        "released_at": rel_time.isoformat(),
        "part": part,
        "old_version": old_v,
        "new_version": new_v,
        "commit_sha": sha,
        "outcome": "live",
    }
    return [release_row], controls, {"variant": variant, "severity": severity, "part": part}
