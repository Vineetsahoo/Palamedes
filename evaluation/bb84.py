"""Teaching demo: two people share a key with single particles of light (BB84, 1984).

    python -m evaluation.bb84

A listener has to guess how to measure each particle. Half of the guesses are wrong, and each
wrong guess gives a random answer, so about a quarter of the key bits stop matching.
Palamedes does not use this. Real use needs special hardware. This is a plain simulation.
"""

from __future__ import annotations

import random


def exchange(particles: int, listener: bool, seed: int) -> dict[str, float]:
    """Send particles and compare the bits where both people measured in the same way."""
    rng = random.Random(seed)
    kept = errors = 0
    for _ in range(particles):
        bit, sent_as = rng.getrandbits(1), rng.getrandbits(1)
        travelling, basis = bit, sent_as
        if listener:
            guess = rng.getrandbits(1)
            if guess != basis:
                travelling = rng.getrandbits(1)
            basis = guess  # the particle leaves in the way it was measured
        measured_as = rng.getrandbits(1)
        received = travelling if measured_as == basis else rng.getrandbits(1)
        if measured_as == sent_as:
            kept += 1
            errors += received != bit
    return {"particles": particles, "kept_bits": kept, "error_rate": errors / max(kept, 1)}


if __name__ == "__main__":
    for listening in (False, True):
        result = exchange(100_000, listening, seed=1)
        print(
            f"listener={listening}: {result['error_rate']:.2%} of {result['kept_bits']} bits differ"
        )
