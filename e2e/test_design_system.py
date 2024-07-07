"""Automated Playwright checks for docs/DESIGN_SYSTEM.md section 10."""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page, expect


def test_design_system_keyboard_focus_and_reduced_motion(page: Page, console_url: str) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.goto(console_url)
    page.keyboard.press("Tab")
    focused_tag = page.evaluate("() => document.activeElement?.tagName")
    assert focused_tag in ("A", "BUTTON", "SELECT", "INPUT")


def test_design_system_possible_attack_visible_without_scrolling(
    page: Page, console_url: str
) -> None:
    for width, height in ((1440, 900), (360, 800)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{console_url}/incidents/inc-m1-seed7")
        pa = page.get_by_test_id("possible-attack")
        expect(pa).to_be_visible()
        box = pa.bounding_box()
        assert box is not None
        assert box["y"] < height, f"Possible attack pushed below fold on {width}x{height}"


def test_design_system_no_raw_hex_in_console_templates() -> None:
    hex_pattern = re.compile(r"#[0-9A-Fa-f]{3,8}")
    for tpl in ("base.html", "incidents.html", "incident_detail.html", "system.html"):
        text = Path("console/templates", tpl).read_text(encoding="utf-8")
        # SVG stroke attributes on evidence sparklines are allowed; CSS styling must use tokens
        non_svg = re.sub(r"<svg[\s\S]*?</svg>", "", text)
        assert not hex_pattern.search(non_svg), f"Raw hex found outside CSS tokens in {tpl}"
