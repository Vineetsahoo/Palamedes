"""Generate Stage 1.3 data profiling & Stage 5 SAMM shift plots (Task 1.3, 5.1)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from palamedes.samm import ScoreDrift, make_edges


def generate_profiling_and_samm_plots(
    data_path: Path = Path("data/hi_small.parquet"),
    out_dir: Path = Path("reports/plots"),
) -> dict[str, object]:
    """Produce payments-per-hour, laundering-per-day, and SAMM shift-detection PNG charts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(data_path)
    df["ts"] = pd.to_datetime(df["event_time"], utc=True)

    hourly = df.set_index("ts").resample("1h").size()
    fig1, ax1 = plt.subplots(figsize=(9, 3.6))
    ax1.plot(hourly.index, hourly.values, color="#0E0C0C", linewidth=1.6)
    ax1.set_title("Payments per hour (HI-Small local profile)")
    ax1.set_ylabel("Transactions")
    ax1.grid(alpha=0.25)
    fig1.tight_layout()
    p_hour = out_dir / "payments_per_hour.png"
    fig1.savefig(p_hour, dpi=140)
    plt.close(fig1)

    daily = df.groupby(df["ts"].dt.date)["Is Laundering"].agg(["count", "sum"])
    fig2, ax2 = plt.subplots(figsize=(9, 3.6))
    ax2.bar(range(len(daily)), daily["sum"].values, color="#C8151C")
    ax2.set_xticks(range(len(daily)))
    ax2.set_xticklabels([str(d) for d in daily.index], rotation=35, ha="right", fontsize=8)
    ax2.set_title("Laundering transactions per day")
    ax2.set_ylabel("Laundering count")
    fig2.tight_layout()
    p_day = out_dir / "laundering_per_day.png"
    fig2.savefig(p_day, dpi=140)
    plt.close(fig2)

    # Stage 5.1 SAMM shift plot
    rng = np.random.default_rng(42)
    calm = np.clip(rng.beta(0.6, 12.0, size=1400), 0.0, 1.0)
    shifted = np.clip(rng.beta(3.2, 3.5, size=600), 0.0, 1.0)
    all_scores = np.concatenate([calm, shifted])
    det = ScoreDrift(
        edges=make_edges(calm[:600].tolist()), n_t=100, n_r=300, every=20, hold=5, warmup=20
    )
    signals: list[float] = []
    limits: list[float] = []
    for s in all_scores:
        r = det.update(float(s))
        if r is not None:
            signals.append(r.signal)
            limits.append(r.threshold if r.threshold is not None else float("nan"))

    fig3, ax3 = plt.subplots(figsize=(9, 3.6))
    ax3.plot(signals, color="#0E0C0C", label="SAMM JSD signal")
    ax3.plot(limits, color="#1C22E6", linestyle="--", label="95th pct limit")
    ax3.axvline(x=max(0, len(signals) - 30), color="#C8151C", linestyle=":", label="Shift injected")
    ax3.set_title("SAMM Score Drift Detection on Injected Shift")
    ax3.legend(loc="upper left")
    fig3.tight_layout()
    p_samm = out_dir / "samm_shift.png"
    fig3.savefig(p_samm, dpi=140)
    plt.close(fig3)

    return {
        "rows": len(df),
        "days": len(daily),
        "laundering_total": int(df["Is Laundering"].sum()),
        "plots": [str(p_hour), str(p_day), str(p_samm)],
    }


if __name__ == "__main__":
    import json

    print(json.dumps(generate_profiling_and_samm_plots(), indent=2))
