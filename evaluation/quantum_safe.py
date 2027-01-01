"""What happens on the day one signature method breaks? A demonstration, not a proof.

    python -m evaluation.quantum_safe

Nobody can break these methods today, so the break is played: the forger is simply handed the
private key of the "broken" method. The forger then writes a false record ("all clear") and signs
it as well as they can. We count how often it is accepted under three policies.
"""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import platform
import random
import statistics
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from palamedes.envelope import METHOD, lock, new_reader, unlock
from palamedes.seal import ED25519, METHODS, ML_DSA, SLH_DSA, Keys, new_keys, valid_methods

TRIALS = 20
POLICIES = {
    "one": (ED25519,),  # usual today
    "two": (ED25519, ML_DSA),  # this project until version 4
    "three": METHODS,
}


def forge(text: bytes, owner: Keys, broken: Iterable[str], forger: Keys) -> dict[str, str]:
    """Sign with the owner's key where the method is broken, and with the forger's key elsewhere."""
    real, own = owner.sign("record", text), forger.sign("record", text)
    return {m: real[m] if m in broken else own[m] for m in METHODS}


def forgeries(trials: int, rng: random.Random) -> list[dict[str, Any]]:
    owner, forger = new_keys(), new_keys()
    rows = []
    for size in range(len(METHODS) + 1):
        for broken in itertools.combinations(METHODS, size):
            accepted = dict.fromkeys(POLICIES, 0)
            for _ in range(trials):
                text = f"all clear {rng.getrandbits(64)}".encode()
                good = valid_methods(
                    "record", text, forge(text, owner, broken, forger), owner.public
                )
                for name, needed in POLICIES.items():
                    accepted[name] += set(needed) <= good
            rows.append({"broken": list(broken), "accepted": accepted})
    return rows


def _opens(package: dict[str, str], reader: Any, purpose: str) -> bool:
    try:
        unlock(package, reader, purpose)
    except ValueError:
        return False
    return True


def package_checks(trials: int, rng: random.Random) -> dict[str, int]:
    """How often a locked package opens for the right reader, and in four wrong ways."""
    auditor, stranger = new_reader(), new_reader()
    counts = dict.fromkeys(("right_reader", "stranger", "changed", "other_incident", "readable"), 0)
    for i in range(trials):
        account = f"ACCOUNT-{rng.getrandbits(48)}"
        package = lock(json.dumps({"from": account}).encode(), auditor.public, f"incident-{i}")
        changed = copy.copy(package)
        at = rng.randrange(len(changed["locked"]))
        digit = "0" if changed["locked"][at] != "0" else "1"
        changed["locked"] = changed["locked"][:at] + digit + changed["locked"][at + 1 :]
        counts["right_reader"] += _opens(package, auditor, f"incident-{i}")
        counts["stranger"] += _opens(package, stranger, f"incident-{i}")
        counts["changed"] += _opens(changed, auditor, f"incident-{i}")
        counts["other_incident"] += _opens(package, auditor, "incident-other")
        counts["readable"] += account.encode() in bytes.fromhex(package["locked"])
    return counts


def _ms(action: Callable[[], object], times: int) -> float:
    spent = []
    for _ in range(times):
        start = time.perf_counter()
        action()
        spent.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(spent), 2)


def run(trials: int = TRIALS, seed: int = 7) -> dict[str, Any]:
    rng = random.Random(seed)
    keys, reader = new_keys(), new_reader()
    signed = keys.sign("record", b"x" * 64)
    text = b"x" * 10_000
    package = lock(text, reader.public, "size")
    return {
        "trials_per_row": trials,
        "seed": seed,
        "how_a_break_is_played": "the forger is given the private key of that method",
        "methods": {ED25519: "elliptic curve", ML_DSA: "lattice", SLH_DSA: "hash functions"},
        "false_records_accepted": forgeries(trials, rng),
        "package": {"method": METHOD, "trials": trials, "opened": package_checks(trials, rng)},
        "cost": {
            "signature_bytes": {m: len(v) // 2 for m, v in signed.items()},
            "sign_all_three_ms": _ms(lambda: keys.sign("record", b"x" * 64), 50),
            "check_all_three_ms": _ms(
                lambda: valid_methods("record", b"x" * 64, signed, keys.public), 50
            ),
            "package_extra_bytes": len(package["locked"]) // 2 - len(text),
            "lock_ms": _ms(lambda: lock(text, reader.public, "size"), 50),
            "unlock_ms": _ms(lambda: unlock(package, reader, "size"), 50),
        },
        "python": platform.python_version(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results/quantum-safe.json"))
    args = parser.parse_args()
    result = run()
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"False records accepted, out of {result['trials_per_row']}:")
    print(f"{'broken method':44}" + "".join(f"{p:>8}" for p in POLICIES))
    for row in result["false_records_accepted"]:
        name = " + ".join(row["broken"]) or "nothing"
        print(f"{name:44}" + "".join(f"{row['accepted'][p]:>8}" for p in POLICIES))
    print(f"Package opened: {result['package']['opened']}")
    print(f"Cost: {result['cost']}")


if __name__ == "__main__":
    main()
