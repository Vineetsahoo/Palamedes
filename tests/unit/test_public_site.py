"""The public website must stand alone: no console, no server calls, nothing missing."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from scripts.build_site import ROOT, build
from scripts.record_scenarios import LEVELS, RECIPES, record


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site") / "dist"
    build(out)
    return out


def test_console_is_not_published(site: Path) -> None:
    html = (site / "index.html").read_text(encoding="utf-8")
    assert "/incidents" not in re.sub(r'data-what="[^"]*"', "", html).replace("ops.incidents", "")
    assert not re.search(r'(?:href|src|action)="/(?:incidents|system|api)', html)
    allowed = {"index.html", "404.html", "robots.txt", "static", "assets", "data"}
    assert {path.name for path in site.iterdir()} == allowed


def test_every_file_the_pages_name_exists(site: Path) -> None:
    named: set[str] = set()
    for page in ("index.html", "404.html"):
        html = (site / page).read_text(encoding="utf-8")
        named |= set(re.findall(r'(?:src|href|data-results)="(/[^"#]+)"', html))
        for srcset in re.findall(r'srcset="([^"]+)"', html):
            named |= {part.split()[0] for part in srcset.split(", ")}
    for sheet in (site / "static").glob("*.css"):
        named |= set(re.findall(r'url\("(/[^"]+)"\)', sheet.read_text(encoding="utf-8")))
    assert named
    assert [name for name in sorted(named) if not (site / name[1:]).is_file()] == []


def test_recorded_answers_match_the_simulator() -> None:
    saved = json.loads((ROOT / "site/scenarios.json").read_text(encoding="utf-8"))
    assert saved == record(), "Run `make site-data` and commit site/scenarios.json"


def test_every_choice_on_the_page_has_an_answer(site: Path) -> None:
    html = (site / "index.html").read_text(encoding="utf-8")
    results = json.loads((site / "data/scenarios.json").read_text(encoding="utf-8"))["results"]
    form = html[html.index('id="lab-sim-form"') :]
    choices = set(re.findall(r'<option value="([A-Z]\d)"', form))
    assert choices == set(RECIPES)
    assert set(results) == {f"{recipe}-{level}" for recipe in choices for level in LEVELS}


def test_a_missed_attack_is_said_openly() -> None:
    results = json.loads((ROOT / "site/scenarios.json").read_text(encoding="utf-8"))["results"]
    missed = results["M3-medium"]
    assert "attack" in missed["verdict"].lower() or any("Known miss" in x for x in missed["lines"])
