"""Detector handler: SAMM drift detection with persisted snapshot across restarts."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from palamedes.samm import DriftReading, DriftSnapshot, ScoreDrift, make_edges


class DetectorProcessor:
    """Wraps ScoreDrift with JSON state checkpointing so restarts never lose history."""

    def __init__(self, drift: ScoreDrift, state_path: Path | None = None) -> None:
        self.drift = drift
        self.state_path = state_path

    @classmethod
    def create_or_restore(
        cls,
        state_path: Path | None,
        n_t: int = 2500,
        n_r: int = 15000,
        pct: float = 95.0,
        history: int = 2000,
        every: int = 200,
        hold: int = 5,
        warmup: int = 100,
        threshold_mode: Literal["percentile", "spear"] = "percentile",
    ) -> DetectorProcessor:
        if state_path is not None and state_path.exists():
            raw: dict[str, Any] = json.loads(state_path.read_text(encoding="utf-8"))
            mode_raw = str(raw.get("threshold_mode", threshold_mode))
            mode: Literal["percentile", "spear"] = "spear" if mode_raw == "spear" else "percentile"
            spear_val = raw.get("spear_limit")
            snap = DriftSnapshot(
                edges=tuple(float(x) for x in raw["edges"]),
                n_t=int(raw["n_t"]),
                n_r=int(raw["n_r"]),
                pct=float(raw["pct"]),
                history=int(raw["history"]),
                every=int(raw["every"]),
                hold=int(raw["hold"]),
                warmup=int(raw["warmup"]),
                t_bins=tuple(int(x) for x in raw["t_bins"]),
                r_bins=tuple(int(x) for x in raw["r_bins"]),
                past=tuple(float(x) for x in raw["past"]),
                seen=int(raw["seen"]),
                above=int(raw["above"]),
                threshold_mode=mode,
                spear_limit=float(spear_val) if spear_val is not None else None,
            )
            return cls(ScoreDrift.from_snapshot(snap), state_path=state_path)

        edges = make_edges([])
        return cls(
            ScoreDrift(
                edges=edges,
                n_t=n_t,
                n_r=n_r,
                pct=pct,
                history=history,
                every=every,
                hold=hold,
                warmup=warmup,
                threshold_mode=threshold_mode,
            ),
            state_path=state_path,
        )

    def save_state(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        snap = self.drift.snapshot()
        # Replace the file in one step, so a crash never leaves half a file behind.
        partial = self.state_path.with_name(self.state_path.name + ".tmp")
        partial.write_text(json.dumps(asdict(snap)), encoding="utf-8")
        os.replace(partial, self.state_path)

    def process_score_event(self, scored: Mapping[str, object]) -> DriftReading | None:
        """Ignore shadow scores; update SAMM detector on primary production scores."""
        if bool(scored.get("is_shadow", False)):
            return None
        score = float(scored["score"])  # type: ignore[arg-type]
        reading = self.drift.update(score)
        if reading is not None:
            self.save_state()
        return reading
