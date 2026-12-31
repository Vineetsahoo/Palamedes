"""The case study: its numbers come from the result files, and the PDF is not out of date."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from scripts.build_case_study import MARK, OUTPUT, fingerprint, render

ROOT = Path(__file__).resolve().parents[2]


def test_the_saved_pdf_was_made_from_the_current_text() -> None:
    """If this fails, run `make case-study`."""
    assert MARK.read_text(encoding="utf-8").strip() == fingerprint()
    assert OUTPUT.read_bytes().startswith(b"%PDF")


def test_the_main_numbers_are_the_measured_ones() -> None:
    page = " ".join(re.sub(r"<[^>]+>", " ", render()).split())
    with (ROOT / "evaluation/results/network_test_hours.csv").open(encoding="utf-8") as handle:
        rows = [
            r
            for r in csv.DictReader(handle)
            if r["case"] == "attack" and r["release"] == "loose_limit" and r["extra"] == "50"
        ]
    for column, sentence in (
        ("says_today", "With 50 extra alerts, the old rule reported {}% of the attacks"),
        ("says_twice_linked", "Looking twice stayed at {}% throughout"),
    ):
        share = 100 * sum(r[column] == "True" for r in rows) / len(rows)
        assert sentence.format(int(share + 0.5)) in page


def test_it_says_what_must_be_said() -> None:
    page = " ".join(re.sub(r"<[^>]+>", " ", render()).split())
    facts = json.loads((ROOT / "evaluation/results/network_test.json").read_text())
    assert f"only {facts['attack_hours']} of {facts['attack_attempts']} attack attempts" in page
    assert "not affiliated with or endorsed by them" in page
    assert "Up to 50 extra alerts, that check alone does as well as my full repair" in page
    for word in ("quantum-proof", "first ever", "in collaboration with"):
        assert word not in page.lower()


def test_the_report_admits_where_the_method_fails() -> None:
    page = " ".join(re.sub(r"<[^>]+>", " ", render()).split())
    with (ROOT / "evaluation/results/extra_stress.csv").open(encoding="utf-8") as handle:
        rows = {(r["case"], float(r["level"]), r["method"]): r for r in csv.DictReader(handle)}
    assert float(rows["busy_both", 5, "twice_linked"]["warned"]) == 1.0
    assert "looking twice fails too" in page
    assert "this result is too small to judge" in page
