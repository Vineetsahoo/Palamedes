"""SAMM window-size comparison and false-alarms-per-day study (Stage 5.3)."""

from __future__ import annotations

import numpy as np

from palamedes.samm import ScoreDrift, make_edges


def evaluate_window_sizes(
    seed: int = 42,
    window_configs: tuple[tuple[int, int], ...] = ((100, 600), (250, 1500), (500, 3000)),
) -> list[dict[str, float | int]]:
    """Measure false alarms per simulated day across SAMM window sizes."""
    rng = np.random.default_rng(seed)
    # 4000 calm baseline scores + 1000 shifted scores
    calm_scores = np.clip(rng.beta(0.6, 12.0, size=4000), 0.0, 1.0)
    edges = make_edges(calm_scores[:1000].tolist())

    results: list[dict[str, float | int]] = []
    for n_t, n_r in window_configs:
        detector = ScoreDrift(
            edges=edges, n_t=n_t, n_r=n_r, every=max(20, n_t // 5), hold=5, warmup=40
        )
        false_alarms = 0
        for s in calm_scores:
            res = detector.update(float(s))
            if res is not None and res.alarm:
                false_alarms += 1
        results.append(
            {
                "n_t": n_t,
                "n_r": n_r,
                "false_alarms": false_alarms,
                "false_alarms_per_day": round(false_alarms / 2.0, 3),
            }
        )
    return results


if __name__ == "__main__":
    for row in evaluate_window_sizes():
        print(row)
