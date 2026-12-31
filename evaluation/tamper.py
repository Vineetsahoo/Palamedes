"""Five attacks on the evidence, with the seal off and on (design section 6).

    python -m evaluation.tamper

"Off" is today's record: plain JSON that is accepted when it can be read. The seed makes the
attacks repeatable. The keys are new in every run, are never saved, and do not change the counts.
"""

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from palamedes.seal import (
    Keys,
    approve,
    canonical,
    check_approvals,
    check_chain,
    check_file,
    new_keys,
    seal_file,
    seal_record,
)

TRIALS = 200
RECORDS = 20


def example_body(number: int, rng: random.Random) -> dict[str, Any]:
    """An evidence record with the same fields as a real one and made-up values."""
    return {
        "number": number,
        "verdict": "bad_release_and_possible_attack",
        "stage": "final",
        "evidence": {
            "alert_rate_ratio": round(rng.uniform(1, 20), 3),
            "top_account_share": round(rng.random(), 3),
            "alerts_removed": round(rng.random(), 3),
            "alerts_left": rng.randint(5, 90),
            "share_left": round(rng.random(), 3),
            "share_left_chance": round(rng.random(), 3),
            "unavailable": {"error_ratio": "elasticsearch_down"},
        },
        "models": {
            "current": f"{rng.getrandbits(256):064x}",
            "older": f"{rng.getrandbits(256):064x}",
        },
        "gate": {"attack_still_found": True, "no_data_lost": True, "problem_is_gone": True},
    }


def readable(records: list[dict[str, Any]]) -> bool:
    """The check without a seal: every line is JSON and has a verdict."""
    return all("verdict" in json.loads(json.dumps(r))["body"] for r in records)


def edit(chain: list[dict[str, Any]], rng: random.Random) -> None:
    record = rng.choice(chain[:-1])
    record["body"]["evidence"]["alerts_left"] += rng.randint(1, 50)


def delete(chain: list[dict[str, Any]], rng: random.Random) -> None:
    del chain[rng.randrange(1, len(chain) - 1)]


def swap(chain: list[dict[str, Any]], rng: random.Random) -> None:
    i, j = rng.sample(range(len(chain)), 2)
    chain[i], chain[j] = chain[j], chain[i]


def attack_records(
    change: Callable[[list[dict[str, Any]], random.Random], None],
    chain: list[dict[str, Any]],
    keys: Keys,
    rng: random.Random,
) -> tuple[bool, bool]:
    """Return whether the change was accepted without the seal, and with it."""
    bad = copy.deepcopy(chain)
    change(bad, rng)
    return readable(bad), not check_chain(bad, keys.public)


def median_ms(action: Callable[[], object], times: int = 200) -> float:
    spent = []
    for _ in range(times):
        start = time.perf_counter()
        action()
        spent.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(spent), 3)


def run(trials: int = TRIALS, seed: int = 7) -> dict[str, Any]:
    rng = random.Random(seed)
    builder, reviewer, thief = new_keys(), new_keys(), new_keys()
    people = [builder.public, reviewer.public]
    chain: list[dict[str, Any]] = []
    for i in range(RECORDS):
        chain.append(seal_record(example_body(i, rng), chain[-1] if chain else None, builder))
    if check_chain(chain, builder.public, published=chain[-1]["fingerprint"]):
        raise RuntimeError("The untouched chain must pass")

    accepted = {name: [0, 0] for name in ("edit", "delete", "swap", "approve", "model")}
    for _ in range(trials):
        for name, change in (("edit", edit), ("delete", delete), ("swap", swap)):
            off, on = attack_records(change, chain, builder, rng)
            accepted[name][0] += off
            accepted[name][1] += on
        fix = f"{rng.getrandbits(256):064x}"
        # One stolen key, used twice and then helped by a key that nobody knows
        stolen = [approve(fix, builder), approve(fix, builder), approve(fix, thief)]
        accepted["approve"][0] += bool(stolen)  # today one approval is enough
        accepted["approve"][1] += check_approvals(fix, stolen, people)
    with tempfile.TemporaryDirectory() as folder:
        model = Path(folder) / "model.json"
        for _ in range(trials):
            model.write_text(json.dumps({"trees": rng.random()}), encoding="utf-8")
            seal = seal_file(model, builder)
            model.write_text(json.dumps({"trees": rng.random()}), encoding="utf-8")
            accepted["model"][0] += bool(json.loads(model.read_text(encoding="utf-8")))
            accepted["model"][1] += check_file(model, seal, builder.public)

    cut = chain[:-3]
    body = example_body(0, rng)
    return {
        "trials": trials,
        "records_in_chain": RECORDS,
        "seed": seed,
        "accepted_seal_off": {k: v[0] for k, v in accepted.items()},
        "accepted_seal_on": {k: v[1] for k, v in accepted.items()},
        "cut_end": {
            "seen_from_the_chain_alone": bool(check_chain(cut, builder.public)),
            "seen_with_the_published_fingerprint": bool(
                check_chain(cut, builder.public, published=chain[-1]["fingerprint"])
            ),
        },
        "cost": {
            "seal_ms": median_ms(lambda: seal_record(body, None, builder)),
            "check_ms": median_ms(lambda: check_chain([chain[0]], builder.public)),
            "record_bytes_plain": len(canonical(body)),
            "ml_dsa_65_signature_bytes": len(chain[0]["signatures"]["ml-dsa-65"]) // 2,
            "ed25519_signature_bytes": len(chain[0]["signatures"]["ed25519"]) // 2,
        },
        "python": platform.python_version(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results/tamper.json"))
    args = parser.parse_args()
    result = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
