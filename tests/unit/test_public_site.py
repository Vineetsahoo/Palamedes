"""The public website: plain files, no console, and no number that the code did not produce."""

from __future__ import annotations

import csv
import json
import re
from html import unescape
from pathlib import Path

import pytest

from scripts.build_site import build, page_data

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r'(?:src|href)="(/[^"#]*)"')


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site") / "dist"
    build(out)
    return out


@pytest.fixture(scope="module")
def page(site: Path) -> str:
    return (site / "index.html").read_text(encoding="utf-8")


def test_console_is_not_published(site: Path, page: str) -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in site.rglob("*.html"))
    text += (site / "static/website.js").read_text(encoding="utf-8")
    assert "/incidents" not in text
    assert "/api/" not in text
    assert not list(site.rglob("*.py"))
    assert {p.name for p in site.iterdir()} == {
        "index.html", "404.html", "robots.txt", "static", "assets", "palamedes-case-study.pdf"
    }  # fmt: skip


def test_every_file_the_pages_name_exists(site: Path) -> None:
    for html in site.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        names = LINK.findall(text)
        for sources in re.findall(r'srcset="([^"]*)"', text):
            names += [part.split()[0] for part in sources.split(", ")]
        for name in names:
            assert (site / name.lstrip("/")).is_file() or name == "/", f"{name} is missing"
    for sheet in (site / "static").glob("*.css"):
        for name in re.findall(r'url\("(/[^"]+)"\)', sheet.read_text(encoding="utf-8")):
            assert (site / name[1:]).is_file(), f"{name} is missing"


def test_no_picture_is_sent_that_the_page_does_not_use(site: Path, page: str) -> None:
    for path in (site / "assets/web").glob("*.webp"):
        assert path.name in page


def test_the_numbers_come_from_the_result_files(page: str) -> None:
    simulated = json.loads((ROOT / "evaluation/results/simulated.json").read_text())
    tamper = json.loads((ROOT / "evaluation/results/tamper.json").read_text())
    off, on = tamper["accepted_seal_off"], tamper["accepted_seal_on"]
    seen = f"{simulated['before']['attack_reported']} to {simulated['after']['attack_reported']}"
    assert f">{seen}<" in page
    assert f">{sum(off.values()):,} to {sum(on.values())}<" in page


def test_the_slider_uses_the_same_sum_as_the_python_code() -> None:
    example = page_data()["example"]
    attack = example["attack_alerts"]
    for point in example["points"]:
        assert point["share"] == pytest.approx(attack / (attack + point["false_alerts"]), abs=1e-4)
    assert {p["share_left"] for p in example["points"]} == {1.0}


def test_the_main_chart_shows_the_final_test(page: str) -> None:
    with (ROOT / "evaluation/results/network_test.csv").open(encoding="utf-8") as handle:
        rows = {
            (r["method"], int(r["extra"])): r
            for r in csv.DictReader(handle)
            if r["release"] == "loose_limit"
        }
    table = page[page.index('id="results-table"') : page.index('id="other-tests"')]
    for extra in (0, 10, 25, 50, 100, 200, 400):
        cells = [
            f"{int(float(rows[method, extra][column]) * 100 + 0.5001)}%"  # halves go up
            for column in ("reported", "wrong_warnings")
            for method in ("today", "twice_linked")
        ]
        shown = "".join(f"<td>{cell}</td>" for cell in cells)
        assert f'<th scope="row">{extra}</th>{shown}' in table


def test_the_limits_of_the_result_are_on_the_page(page: str) -> None:
    facts = json.loads((ROOT / "evaluation/results/network_test.json").read_text())
    assert f"{facts['attack_hours']} of {facts['attack_attempts']}" in page
    assert "Linked alerts alone did as well" in page
    assert "It warns wrongly when both versions flag customers of one busy account" in page


def test_both_papers_and_the_independence_line_are_there(page: str) -> None:
    for text in ("2306.16424", "1908.04240", "IBM Research", "Feedzai", "not affiliated with"):
        assert text in page


def test_the_page_makes_no_claim_we_cannot_support(page: str) -> None:
    lowered = page.lower()
    for claim in ("quantum-proof", "in collaboration with", "first ever", "99.5", "100% accurate"):
        assert claim not in lowered


def test_no_inline_script(page: str) -> None:
    assert not re.search(r"<script(?![^>]*src=)", page)


def test_the_live_result_counts_every_saved_try(page: str) -> None:
    rows = [
        r
        for name in ("live-repair", "live-repair-repeat")
        for r in json.loads((ROOT / f"evaluation/results/{name}.json").read_text())["results"]
    ]
    passed = sum(r["passed"] for r in rows)
    assert f">{passed} of {len(rows)}<" in page
    assert "Two earlier runs failed" in page


def test_the_break_demo_shows_the_measured_answers(page: str) -> None:
    saved = json.loads((ROOT / "evaluation/results/quantum-safe.json").read_text())
    found = re.search(r'data-rows="([^"]+)"', page)
    assert found is not None
    assert json.loads(unescape(found[1])) == saved["false_records_accepted"]
