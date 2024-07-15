"""SAMM window-size & threshold-mode comparison study (Stage 5.3 + SPEAR benchmark)."""

from __future__ import annotations

from typing import Literal

import numpy as np

from palamedes.samm import ScoreDrift, make_edges


def evaluate_window_sizes(
    seed: int = 42,
    window_configs: tuple[tuple[int, int], ...] = ((100, 600), (250, 1500), (500, 3000)),
    modes: tuple[Literal["percentile", "spear"], ...] = ("percentile", "spear"),
) -> list[dict[str, float | int | str]]:
    """Measure false alarms/day and detection delay across window sizes and threshold modes."""
    rng = np.random.default_rng(seed)
    calm_scores = np.clip(rng.beta(0.6, 12.0, size=4000), 0.0, 1.0)
    shifted_scores = np.clip(rng.beta(3.0, 2.5, size=1000), 0.0, 1.0)
    edges = make_edges(calm_scores[:1000].tolist())

    results: list[dict[str, float | int | str]] = []
    for mode in modes:
        for n_t, n_r in window_configs:
            detector = ScoreDrift(
                edges=edges,
                n_t=n_t,
                n_r=n_r,
                every=max(20, n_t // 5),
                hold=5,
                warmup=40,
                threshold_mode=mode,
            )
            false_alarms = 0
            for s in calm_scores:
                res = detector.update(float(s))
                if res is not None and res.alarm:
                    false_alarms += 1

            shift_delay: int | None = None
            for idx, s in enumerate(shifted_scores, start=1):
                res = detector.update(float(s))
                if res is not None and res.alarm and shift_delay is None:
                    shift_delay = idx

            results.append(
                {
                    "threshold_mode": mode,
                    "n_t": n_t,
                    "n_r": n_r,
                    "false_alarms": false_alarms,
                    "false_alarms_per_day": round(false_alarms / 2.0, 3),
                    "shift_detection_events": shift_delay if shift_delay is not None else -1,
                }
            )
    return results


if __name__ == "__main__":
    for row in evaluate_window_sizes():
        print(row)
