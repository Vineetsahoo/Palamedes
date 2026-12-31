"""Work out the website's example: one attack, more and more false alerts.

    python scripts/worked_example.py

It is an example of the rule and not a test result. The attack is one account that pays 60
others. The false alerts are spread over accounts that never repeat. The shares come from the
same code that Palamedes uses.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from palamedes.concentration import account_share, second_look

ATTACK = 60
STEP = 15
MOST = 600
OUTPUT = ROOT / "site" / "example.json"


def build_example() -> dict[str, Any]:
    attack = [("hub", f"receiver-{i}") for i in range(ATTACK)]
    calm = [(f"calm-a{i}", f"calm-b{i}") for i in range(300)]
    look = second_look(attack, calm)
    points = []
    for false_alerts in range(0, MOST + 1, STEP):
        noise = [(f"a{i}", f"b{i}") for i in range(false_alerts)]
        points.append(
            {
                "false_alerts": false_alerts,
                "share": round(account_share(attack + noise), 4),
                "share_left": look.share_left,
                "chance": round(look.chance_limit or 0.0, 4),
            }
        )
    return {"attack_alerts": ATTACK, "limit": 0.30, "points": points}


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(build_example(), indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
