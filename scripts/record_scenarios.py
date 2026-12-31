"""Record what the simulator answers, so the public website can show it without a server.

Run ``make site-data`` after a change to the injector, the evidence or the decision rules.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from console.store import ConsoleIncidentView, PalamedesConsoleStore

OUTPUT = ROOT / "site" / "scenarios.json"
RECIPES = [
    "M1",
    "M2",
    "M3",
    "A1",
    "A2",
    "A3",
    "A4",
    "R1",
    "R2",
    "R3",
    "P1",
    "P2",
    "P3",
    "P4",
    "P5",
    "P6",
    "P7",
    "P8",
    "D1",
    "D2",
    "D3",
    "D4",
]
WITH_ATTACK = {"M1", "M2", "M3", "A1", "A2", "A3", "A4", "D4"}
LEVELS = ("easy", "medium", "hard")
SEED = 7
MEASURED = {
    "invalid_rate": "Invalid payments: {now}, normally {normal}.",
    "alert_rate_ratio": "Alert rate: {now} the normal rate.",
    "top_account_share": "{now} of alerts touch the same ten accounts, normally {normal}.",
    "dbt_failed": "Failed data tests: {now}.",
    "share_left": "Without the false alerts, {now} touch the same ten accounts. Chance gives {normal}.",
}
OTHER = {
    "volume_ratio": "There are far more payments than usual, spread over many accounts.",
    "duplicate_rate": "Many payments arrive more than once.",
    "lag_ratio": "One service is falling behind.",
    "missing_signal": "One part has gone silent.",
    "alerts_removed": "The extra alerts disappear when the older version scores the same payments.",
}


def describe(recipe: str, view: ConsoleIncidentView) -> dict[str, Any]:
    """Turn one simulated incident into the few lines that the website shows."""
    rows = {row.key: row for row in view.evidence_rows}
    lines = []
    for reason in view.reasons:
        if reason in MEASURED:
            row = rows[reason]
            lines.append(MEASURED[reason].format(now=row.now_display, normal=row.normal_display))
        else:
            lines.append(OTHER[reason])
    if not lines:
        lines.append("No cause passed its limit, so a person has to look.")
    if view.possible_attack:
        lines.append("An attack is possible, so the fraud team is called too.")
    if recipe in WITH_ATTACK and view.verdict != "attack" and not view.possible_attack:
        lines.append(
            "Known miss: this scenario also contains an attack, and this version does not report it."
        )
    if view.repair:
        passed = view.repair["good_gate"]["passed"]
        outcome = "It passed the replay." if passed else "It failed the replay, so it is blocked."
        lines.append(f"Suggested repair: {view.repair['title'].lower()}. {outcome}")
    verdict = view.verdict_display.capitalize()
    if view.possible_attack:
        verdict += " and possible attack"
    return {"verdict": verdict, "priority": view.priority, "lines": lines}


def record() -> dict[str, Any]:
    """Run every recipe at every level with one fixed seed."""
    store = PalamedesConsoleStore(repo_root=ROOT)
    return {
        "seed": SEED,
        "results": {
            f"{recipe}-{level}": describe(
                recipe, store.simulate_incident(incident_type=recipe, severity=level, seed=SEED)
            )
            for recipe in RECIPES
            for level in LEVELS
        },
    }


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(record(), indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
