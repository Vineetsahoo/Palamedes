"""Check the files in data/, or make a small made-up sample with the same columns.

The sample is ours, not IBM's. Results from it say nothing about HI-Small.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import UTC
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def generate_local_hi_small_sample(out_path: Path, n_rows: int = 2500, seed: int = 42) -> Path:
    """Make a repeatable sample with HI-Small's columns, in time order, for local work."""
    from datetime import datetime, timedelta

    import numpy as np
    import pandas as pd

    from injector.attacks import generate_attack_events
    from injector.core import make_normal_event

    rng = np.random.default_rng(seed)
    start = datetime(2022, 9, 1, 0, 0, tzinfo=UTC)
    rows: list[dict[str, object]] = []
    for i in range(n_rows):
        ev = make_normal_event(rng, start + timedelta(minutes=i * 5))
        ev["Is Laundering"] = 0
        rows.append(ev)

    atk_evs, _, _ = generate_attack_events("A1", "medium", rng, start + timedelta(days=5), 60)
    for ev in atk_evs:
        ev["Is Laundering"] = 1
        rows.append(ev)

    df = pd.DataFrame(rows)
    df = df.sort_values("event_time").reset_index(drop=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, index=False)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify HI-Small dataset in data/")
    parser.add_argument(
        "--generate-sample",
        action="store_true",
        help="Generate deterministic synthetic sample if missing",
    )
    args = parser.parse_args()

    data_dir = Path("data")
    candidates = list(data_dir.glob("*.parquet")) + list(data_dir.glob("*.csv"))
    if not candidates and args.generate_sample:
        generate_local_hi_small_sample(data_dir / "hi_small.parquet")
        candidates = list(data_dir.glob("*.parquet"))

    if not candidates:
        print(
            "No HI-Small dataset found in data/. Download 'IBM Transactions for Anti Money Laundering (AML)' "
            "from Kaggle (HI-Small_Trans.csv) and convert to data/hi_small.parquet, or run with --generate-sample.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    import pandas as pd

    for path in sorted(candidates):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
        made_up = " | made-up sample, not IBM's data" if len(df) < 1_000_000 else ""
        print(f"File: {path} | rows={len(df)} | cols={len(df.columns)} | sha256={sha}...{made_up}")


if __name__ == "__main__":
    main()
