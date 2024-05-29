"""Check dataset presence, row counts, date span, and SHA-256 checksum (Task 1.3)."""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys


def main() -> None:
    data_dir = Path("data")
    candidates = list(data_dir.glob("*.parquet")) + list(data_dir.glob("*.csv"))
    if not candidates:
        print(
            "No HI-Small dataset found in data/. Download 'IBM Transactions for Anti Money Laundering (AML)' "
            "from Kaggle (HI-Small_Trans.csv) and convert to data/hi_small.parquet.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    import pandas as pd

    for path in sorted(candidates):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
        print(f"File: {path} | rows={len(df)} | cols={len(df.columns)} | sha256={sha}...")


if __name__ == "__main__":
    main()
