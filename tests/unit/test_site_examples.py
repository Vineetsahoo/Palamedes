"""The numbers behind the website's worked example and the quantum teaching demo."""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.bb84 import exchange
from scripts.worked_example import build_example

ROOT = Path(__file__).resolve().parents[2]


def test_the_attack_drops_below_the_limit_and_comes_back() -> None:
    points = build_example()["points"]
    assert points[0]["share"] == 1.0
    assert points[-1]["share"] < 0.30
    assert all(p["share_left"] > p["chance"] for p in points)
    hidden = [p["false_alerts"] for p in points if p["share"] < 0.30]
    assert hidden[0] == 150  # 60 real alerts, so 2.5 false ones for each


def test_the_saved_example_matches_the_code() -> None:
    saved = json.loads((ROOT / "site/example.json").read_text(encoding="utf-8"))
    assert saved == build_example()


def test_listening_in_causes_errors() -> None:
    assert exchange(20_000, listener=False, seed=1)["error_rate"] == 0.0
    assert 0.23 < exchange(20_000, listener=True, seed=1)["error_rate"] < 0.27
