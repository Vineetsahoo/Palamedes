"""Browser tests: a failed or slow request must never look like success."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, Route, expect

ACTIONS = ["Mark verdict wrong", "Accept alert", "Export replay pack", "Close incident"]


def _refuse(route: Route) -> None:
    if route.request.method == "POST":
        route.fulfill(status=503, content_type="application/json", body='{"detail": "Not stored"}')
    else:
        route.continue_()


@pytest.mark.parametrize("button", ACTIONS)
@pytest.mark.parametrize("offline", [False, True])
def test_failed_action_is_shown(
    page: Page, console_url: str, button: str, offline: bool
) -> None:
    page.goto(f"{console_url}/incidents/inc-d1-release")
    handler = (lambda r: r.abort()) if offline else _refuse
    page.route("**/api/incidents/**", handler)
    page.get_by_role("button", name=button).click()
    expect(page.get_by_test_id("alert-status")).to_contain_text("Not done")
    expect(page.get_by_role("button", name=button)).to_be_enabled()


def test_action_message_is_not_overwritten_by_the_next_poll(page: Page, console_url: str) -> None:
    page.goto(f"{console_url}/incidents/inc-d1-release")
    with page.expect_response(
        lambda r: r.request.method == "GET" and "/api/" in r.url, timeout=9000
    ):
        page.get_by_role("button", name="Mark verdict right").click()
    page.wait_for_timeout(300)
    expect(page.get_by_test_id("alert-status")).to_contain_text("Feedback saved")


def test_close_button_goes_away_after_closing(page: Page, console_url: str) -> None:
    incident = page.request.post(
        f"{console_url}/api/simulate", data={"incident_type": "A1", "seed": 5}
    ).json()
    page.goto(f"{console_url}{incident['console_url']}")
    page.get_by_role("button", name="Close incident").click()
    expect(page.get_by_test_id("alert-status")).to_contain_text("closed at")
    expect(page.get_by_role("button", name="Close incident")).to_be_hidden()


@pytest.mark.parametrize(
    ("path", "button", "output"),
    [
        ("/incidents", "Run simulation", "#sim-status"),
        ("/", "Run live diagnosis", "#lab-sim-result"),
    ],
)
def test_simulation_without_a_connection_says_so(
    page: Page, console_url: str, path: str, button: str, output: str
) -> None:
    page.goto(f"{console_url}{path}")
    page.route("**/api/simulate", lambda r: r.abort())
    page.get_by_role("button", name=button).click()
    expect(page.locator(output)).to_contain_text("did not answer")
    expect(page.get_by_role("button", name=button)).to_be_enabled()


def test_system_page_shows_the_component_that_was_stopped(page: Page, console_url: str) -> None:
    page.goto(f"{console_url}/system")
    page.get_by_role("button", name=re.compile("^Scorer")).click()
    page.get_by_role("button", name="Simulate silent stop").click()
    expect(page.locator("#insp-name")).to_have_text("Scorer")
    expect(page.locator("#insp-now")).to_contain_text("Silent")
    page.get_by_role("button", name="Restore component").click()
    expect(page.get_by_role("button", name="Simulate silent stop")).to_be_visible()
    page.route("**/api/system/**", lambda r: r.abort())
    page.get_by_role("button", name="Simulate silent stop").click()
    expect(page.locator("#insp-now")).to_contain_text("Not done")


def test_pages_run_without_blocked_scripts(page: Page, console_url: str) -> None:
    problems: list[str] = []
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    for path in ("/", "/incidents", "/incidents/inc-m1-seed7", "/system"):
        page.goto(f"{console_url}{path}")
    page.goto(f"{console_url}/incidents/inc-m1-seed7/repair")
    page.get_by_role("button", name=re.compile("Raise the alert limit")).click()
    assert problems == []
