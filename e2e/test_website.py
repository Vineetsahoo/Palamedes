"""Playwright verification for the 11-scene interactive Website, Wireframe, and Responsive UI."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_website_scenes_wireframe_and_interactive_lab(page: Page, console_url: str) -> None:
    page.goto(console_url)
    expect(page).to_have_title(re.compile("Palamedes"))

    # All 11 story scenes + wireframe section present and assets loaded
    for idx in range(1, 12):
        scene = page.locator(f"#scene-{idx:02d}")
        expect(scene).to_be_attached()

    # Check key asset images load without broken naturalWidth
    loaded_images = page.evaluate(
        "() => [...document.querySelectorAll('img')].every(img => img.complete && img.naturalWidth > 0)"
    )
    assert loaded_images is True

    # Test interactive architecture wireframe click
    page.locator('#wireframe button:has-text("04. Drift Detector")').click()
    expect(page.locator("#wf-detail-title")).to_have_text("SAMM Drift Detector")

    # Test interactive 13-step hyperframe scrubber
    page.locator('#wireframe button:has-text("Frame 09")').click()
    expect(page.locator("#hf-detail-title")).to_contain_text("Frame 09")

    # Test live simulator on the website
    page.locator("#lab-type").select_option("M1")
    page.get_by_role("button", name="Run live diagnosis").click()
    expect(page.locator("#lab-sim-result")).to_contain_text("PIPELINE FAULT", timeout=10_000)


def test_website_mobile_360px_no_horizontal_overflow(page: Page, console_url: str) -> None:
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(f"{console_url}/incidents/inc-m1-seed7")
    expect(page.get_by_test_id("verdict")).to_be_visible()
    expect(page.get_by_test_id("possible-attack")).to_be_visible()
    has_overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > window.innerWidth + 2"
    )
    assert has_overflow is False
