"""Extra tests after the final result. They measure the method again and never change it.

python -m evaluation.extra seed --seed 8       # HI-Small again, with another seed
python -m evaluation.extra li-small            # IBM's LI-Small, which was never used before
python -m evaluation.extra stress              # busy accounts and attackers who adapt
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluation.ibm_data import read_patterns
from evaluation.network import load_network, report, run, say
from evaluation.stress import stress_hour, summarise

MAIN_SEED = 7


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=["seed", "li-small", "stress"])
    parser.add_argument("--seed", type=int, default=MAIN_SEED)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--rows", action="store_true", help="also print the result files")
    args = parser.parse_args()
    if args.test == "seed" and args.seed == MAIN_SEED:
        raise SystemExit("Seed 7 is the final test. It ran once and is not repeated.")
    if args.test != "seed" and args.seed != MAIN_SEED:
        raise SystemExit("Only the seed test takes another seed.")
    data = "LI-Small" if args.test == "li-small" else "HI-Small"
    name = f"extra_seed_{args.seed}" if args.test == "seed" else f"extra_{args.test}"
    name = name.replace("-", "_")
    result_file = args.out / f"{name}_hours.csv"
    if result_file.exists():
        raise SystemExit(f"{result_file} exists. Each extra test runs once.")

    table, facts = run(
        load_network(args.data / f"{data}_Trans.csv"),
        read_patterns(args.data / f"{data}_Patterns.txt"),
        "test",
        seed=args.seed,
        instead=stress_hour if args.test == "stress" else None,
    )
    facts = {"data": data, **facts}
    if args.test == "stress":
        table = table[table["case"] != "as_is"].dropna(axis="columns", how="all")
        summary = summarise(table)
    else:
        # The limit of the old rule stays the one from the practice days of HI-Small.
        settings = json.loads((args.out / "network_settings.json").read_text(encoding="utf-8"))
        summary, facts = report(say(table, settings["lower_limit"]), {**facts, **settings})
        table = say(table, settings["lower_limit"])
    files = {
        result_file: table.to_csv(index=False),
        args.out / f"{name}.csv": summary.round(4).to_csv(index=False),
        args.out / f"{name}.json": json.dumps(facts, indent=2) + "\n",
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
        if args.rows:
            print(f"FILE-BEGIN {path.name}\n{text}FILE-END")


if __name__ == "__main__":
    main()
