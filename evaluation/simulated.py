"""Before and after the second look, on the project's own simulator.

    python -m evaluation.simulated

The simulator uses fixed scores and made-up attacks, so this shows that the rule works as
intended. It says nothing about how often the problem happens. That needs IBM's data:
`evaluation/hidden_attack.py`.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from evaluation import pack as pack_module
from evaluation.hidden_attack import wilson
from evaluation.pack import ReplayPack, evaluate_pack_offline
from palamedes.schema import AdapterConfig

SEEDS = range(30)
ATTACKS = ("A1", "A2", "A3", "A4")
LEVELS = ("easy", "medium", "hard")
OUTPUT = Path("evaluation/results/simulated.json")


def says_attack(pack: ReplayPack, look_twice: bool) -> bool:
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    if look_twice:
        return "attack" in evaluate_pack_offline(pack, adapter)["verdict"]
    with patch.object(pack_module, "second_look", return_value=None):
        return "attack" in evaluate_pack_offline(pack, adapter)["verdict"]


def run() -> dict[str, Any]:
    base = ReplayPack(
        pack_id="simulated",
        incident_type="M3",
        severity="medium",
        seed=0,
        started_at=datetime(2022, 9, 6, 10, 0, tzinfo=UTC).isoformat(),
        duration_minutes=60,
        model_version="xgb-hi-small-v1.0",
        expected_verdict="",
        has_attack=True,
    )
    mixed = [
        replace(base, severity=level, attack_variant=attack, seed=seed)
        for level in LEVELS
        for attack in ATTACKS
        for seed in SEEDS
    ]
    alone = [
        replace(base, incident_type="D1", severity=level, seed=seed, has_attack=False)
        for level in LEVELS
        for seed in SEEDS
    ]
    result: dict[str, Any] = {"attack_and_bad_release": len(mixed), "bad_release_alone": len(alone)}
    for name, twice in (("before", False), ("after", True)):
        seen = sum(says_attack(p, twice) for p in mixed)
        wrong = sum(says_attack(p, twice) for p in alone)
        result[name] = {
            "attack_reported": seen,
            "attack_reported_range": [round(x, 3) for x in wilson(seen, len(mixed))],
            "wrong_warnings": wrong,
            "wrong_warnings_range": [round(x, 3) for x in wilson(wrong, len(alone))],
        }
    return result


if __name__ == "__main__":
    outcome = run()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(outcome, indent=2))
