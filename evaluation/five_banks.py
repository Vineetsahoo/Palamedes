"""Cut the full view of five mid-size banks out of HI-Small (design section 3).

python -m evaluation.five_banks data/HI-Small_Trans.csv
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.ibm_data import HI_SMALL_ROWS, read_transactions, sha256_of

SEED = 7
BANKS = 5
MIN_LAUNDERING = 30
RANGE = (50_000, 150_000)


def count_banks(parts: Iterable[pd.DataFrame]) -> tuple[Counter[str], Counter[str], int]:
    """Payments and laundering payments seen by each bank, and all rows."""
    seen: Counter[str] = Counter()
    laundering: Counter[str] = Counter()
    rows = 0
    for part in parts:
        rows += len(part)
        inside = part["from_bank"] == part["to_bank"]
        bad = part["label"] == 1
        seen.update(part["from_bank"].value_counts().to_dict())
        seen.update(part.loc[~inside, "to_bank"].value_counts().to_dict())
        laundering.update(part.loc[bad, "from_bank"].value_counts().to_dict())
        laundering.update(part.loc[bad & ~inside, "to_bank"].value_counts().to_dict())
    return seen, laundering, rows


def pick_banks(
    seen: Counter[str],
    laundering: Counter[str],
    size: tuple[int, int] = RANGE,
    count: int = BANKS,
    min_laundering: int = MIN_LAUNDERING,
    seed: int = SEED,
) -> tuple[list[str], tuple[int, int]]:
    """Pick banks at random from the size range. Widen the range only when too few qualify."""
    low, high = size
    while True:
        fit = sorted(
            b for b, n in seen.items() if low <= n <= high and laundering[b] >= min_laundering
        )
        if len(fit) >= count or (low <= 1 and high >= max(seen.values(), default=0)):
            break
        low, high = low // 2, high * 2
    if len(fit) < count:
        raise ValueError(f"Only {len(fit)} banks have enough laundering payments")
    order = np.random.default_rng(seed).permutation(len(fit))
    return [fit[i] for i in order[:count]], (low, high)


def save_banks(
    source: Path, out: Path, expected_rows: int | None = HI_SMALL_ROWS
) -> dict[str, object]:
    """Write one Parquet file for each bank and a note that says exactly what was taken."""
    seen, laundering, rows = count_banks(read_transactions(source))
    if expected_rows is not None and rows != expected_rows:
        raise ValueError(f"Expected {expected_rows} rows, found {rows}. Stop and check the file.")
    banks, used_range = pick_banks(seen, laundering)
    kept: dict[str, list[pd.DataFrame]] = {b: [] for b in banks}
    for part in read_transactions(source):
        for bank in banks:
            kept[bank].append(part[(part["from_bank"] == bank) | (part["to_bank"] == bank)])
    out.mkdir(parents=True, exist_ok=True)
    note: dict[str, object] = {
        "source": source.name,
        "sha256": sha256_of(source),
        "rows": rows,
        "seed": SEED,
        "size_range": list(used_range),
        "banks": {},
    }
    summary: dict[str, dict[str, int]] = {}
    for bank, parts in kept.items():
        frame = pd.concat(parts).sort_values("event_time", kind="stable").reset_index(drop=True)
        frame.to_parquet(out / f"bank_{bank}.parquet", index=False)
        summary[bank] = {"payments": len(frame), "laundering": int(frame["label"].sum())}
    note["banks"] = summary
    (out / "banks.json").write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
    return note


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/banks"))
    args = parser.parse_args()
    print(json.dumps(save_banks(args.source, args.out), indent=2))


if __name__ == "__main__":
    main()
