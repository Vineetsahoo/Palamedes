"""Run the live situations and save every result, also the failed ones.

python -m live.run --on threads --seed 101                 # a few minutes on this computer
python -m live.run --on compose --seed 1 --out live.json   # real containers, needs Docker
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from live.scenario import SITUATIONS, Situation


def _system(name: str) -> Any:
    if name == "compose":
        from live.compose import ComposeSystem

        return ComposeSystem()
    from live.threads import ThreadSystem

    return ThreadSystem(Path("models"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--on", choices=("threads", "compose"), default="threads")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--situations", nargs="*", choices=SITUATIONS, default=list(SITUATIONS))
    parser.add_argument("--rate", type=float, default=100.0, help="payments in one second")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    results = []
    for name in args.situations:
        system = _system(args.on)
        try:
            result = Situation(system, name, args.seed, args.rate).run().as_dict()
        except Exception as exc:  # noqa: BLE001  one broken run must not hide the others
            result = {"situation": name, "seed": args.seed, "passed": False, "error": repr(exc)}
        if not result["passed"] and args.on == "compose":
            print(system.logs(), file=sys.stderr)
        system.stop()
        results.append({"system": args.on, **result})
        print(json.dumps(results[-1]), flush=True)
        if args.out:
            args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
