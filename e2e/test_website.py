"""Playwright checks for the case study page and the phone layout."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Browser, Page, expect


def set_noise(page: Page, value: int) -> None:
    page.locator("#noise").evaluate(
        "(el, v) => { el.value = v; el.dispatchEvent(new Event('input')); }", str(value)
    )


def test_the_attack_is_missed_and_then_found(page: Page, console_url: str) -> None:
    page.goto(console_url)
    expect(page).to_have_title(re.compile("Palamedes"))
    expect(page.locator("#share")).to_have_text("100%")
    set_noise(page, 135)
    expect(page.locator("#verdict")).to_have_text("Palamedes says: attack")
    set_noise(page, 150)
    expect(page.locator("#verdict")).to_contain_text("The attack is missed")
    page.get_by_role("button", name="Look twice").click()
    expect(page.locator("#verdict")).to_have_text("Palamedes says: bad release and possible attack")
    expect(page.locator("#share")).to_have_text("100%")


def test_changing_the_record_breaks_the_seal(page: Page, console_url: str) -> None:
    page.goto(console_url)
    expect(page.locator("#seal")).to_have_text("Seal intact")
    page.locator("#record").fill("Bad release")
    expect(page.locator("#seal")).to_contain_text("Seal broken")
    page.get_by_role("button", name="Put the record back").click()
    expect(page.locator("#seal")).to_have_text("Seal intact")


def test_listening_changes_the_key(page: Page, console_url: str) -> None:
    page.goto(console_url)
    expect(page.locator("#errors")).to_have_text("0%")
    page.get_by_role("button", name="Start listening").click()
    share = int(page.locator("#errors").inner_text().rstrip("%"))
    assert 18 <= share <= 32


def test_the_page_can_be_read_without_javascript(browser: Browser, console_url: str) -> None:
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(console_url)
    expect(page.get_by_role("table", name="The same example as a table")).to_be_visible()
    expect(page.locator(".dial")).to_be_hidden()
    expect(page.locator("#record")).to_be_hidden()
    context.close()


def test_every_picture_loads(page: Page, console_url: str) -> None:
    page.goto(console_url)
    broken = page.evaluate(
        """async () => {
          const all = [...document.images];
          all.forEach((i) => (i.loading = "eager"));
          await Promise.all(all.map((i) => i.decode().catch(() => {})));
          return all.filter((i) => !i.naturalWidth).map((i) => i.src);
        }"""
    )
    assert broken == []


@pytest.mark.parametrize("path", ["", "/incidents/inc-m1-seed7"])
def test_no_sideways_scrolling_at_360px(page: Page, console_url: str, path: str) -> None:
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(f"{console_url}{path}")
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 2


def test_mobile_incident_shows_the_attack(page: Page, console_url: str) -> None:
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(f"{console_url}/incidents/inc-m1-seed7")
    expect(page.get_by_test_id("verdict")).to_be_visible()
    expect(page.get_by_test_id("possible-attack")).to_be_visible()


def test_breaking_two_methods_fools_two_signatures_but_not_three(
    page: Page, console_url: str
) -> None:
    page.goto(console_url)
    page.get_by_role("button", name="Elliptic curves").click()
    page.get_by_role("button", name="Lattices").click()
    answers = page.locator("#policies dd")
    assert answers.all_inner_texts() == ["Forgery accepted", "Forgery accepted", "Forgery refused"]
