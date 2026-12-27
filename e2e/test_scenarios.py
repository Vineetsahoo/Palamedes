"""Playwright browser scenarios S1-S12 (TESTING.md section 3)."""

from __future__ import annotations

import re

import httpx
from playwright.sync_api import Page, expect

from services.notifier.handler import AlertQueueDispatcher, JiraServiceManagementClient


def test_s1_fault_during_attack(page: Page, console_url: str, alerts: object) -> None:
    """S1: M1 fault during attack -> verdict names both, invalid_rate visible, Kibana run_id, one P1 alert."""
    resp = httpx.post(
        f"{console_url}/api/simulate",
        json={"incident_type": "M1", "severity": "medium", "seed": 7, "es_down": True},
        timeout=5.0,
    )
    assert resp.status_code == 200
    data = resp.json()
    inc_id = data["incident_id"]
    alerts.dispatch_for_incident(inc_id, data["verdict"], data["reasons"])  # type: ignore[attr-defined]

    page.goto(f"{console_url}/incidents/{inc_id}")
    expect(page.get_by_test_id("verdict")).to_have_text("Pipeline fault and possible attack")
    expect(page.get_by_test_id("possible-attack")).to_be_visible()
    expect(page.get_by_role("row", name=re.compile("Invalid payments"))).to_be_visible()
    expect(page.get_by_role("link", name="Open logs in Kibana")).to_have_attribute(
        "href", re.compile("run_id%3A")
    )

    sent = alerts.for_incident(inc_id)  # type: ignore[attr-defined]
    assert len(sent) == 1
    assert sent[0]["priority"] == "P1"


def test_s2_sales_rush(page: Page, console_url: str, alerts: object) -> None:
    """S2: R1/R3 sales rush -> P4 alert, no escalation."""
    resp = httpx.post(
        f"{console_url}/api/simulate",
        json={"incident_type": "R3", "severity": "medium", "seed": 19},
        timeout=5.0,
    )
    data = resp.json()
    inc_id = data["incident_id"]
    alerts.dispatch_for_incident(inc_id, data["verdict"], data["reasons"])  # type: ignore[attr-defined]

    page.goto(f"{console_url}/incidents/{inc_id}")
    expect(page.get_by_test_id("verdict")).to_contain_text("Sales rush")
    sent = alerts.for_incident(inc_id)  # type: ignore[attr-defined]
    assert len(sent) == 1
    assert sent[0]["priority"] == "P4"


def test_s3_attack_alone(page: Page, console_url: str, alerts: object) -> None:
    """S3: Attack alone -> P1 alert and Attack verdict."""
    resp = httpx.post(
        f"{console_url}/api/simulate",
        json={"incident_type": "A1", "severity": "medium", "seed": 11},
        timeout=5.0,
    )
    data = resp.json()
    inc_id = data["incident_id"]
    alerts.dispatch_for_incident(inc_id, data["verdict"], data["reasons"])  # type: ignore[attr-defined]

    page.goto(f"{console_url}/incidents/{inc_id}")
    expect(page.get_by_test_id("verdict")).to_have_text("Attack")
    sent = alerts.for_incident(inc_id)  # type: ignore[attr-defined]
    assert len(sent) == 1
    assert sent[0]["priority"] == "P1"


def test_s4_quiet_hour_no_incident_filter(page: Page, console_url: str) -> None:
    """S4: Filtering for undetermined / quiet state renders empty state cleanly with no false alert."""
    page.goto(f"{console_url}/incidents?verdict=undetermined")
    expect(page.get_by_role("heading", name="No incidents match this filter")).to_be_visible()


def test_s5_preliminary_to_final_and_accept(page: Page, console_url: str) -> None:
    """S5: Accepting alert and exporting replay pack updates console status live."""
    import shutil
    from pathlib import Path

    page.goto(f"{console_url}/incidents/inc-m1-seed7")
    expect(page.get_by_test_id("stage")).to_contain_text("Final since 10:34")
    page.get_by_role("button", name="Accept alert").click()
    expect(page.get_by_test_id("alert-status")).to_contain_text("Accepted by You")

    existed_before = Path("packs/inc-m1-seed7").exists()
    try:
        page.get_by_role("button", name="Export replay pack").click()
        expect(page.get_by_test_id("alert-status")).to_contain_text("Replay pack exported")
        assert Path("packs/inc-m1-seed7/pack.json").exists()
    finally:
        if not existed_before:
            shutil.rmtree(Path("packs/inc-m1-seed7"), ignore_errors=True)


def test_s6_alert_service_outage_does_not_block_incident(
    page: Page, console_url: str, fake_alerts_url: str
) -> None:
    """S6: Alert outage never stops incident visibility; queued alert arrives after recovery."""
    resp = httpx.post(
        f"{console_url}/api/simulate",
        json={"incident_type": "A2", "severity": "medium", "seed": 31},
        timeout=5.0,
    )
    data = resp.json()
    inc_id = data["incident_id"]

    page.goto(f"{console_url}/incidents/{inc_id}")
    expect(page.get_by_test_id("verdict")).to_have_text("Attack")

    # Queue against unreachable port first, then recover to real fake_alerts_url
    disp = AlertQueueDispatcher(JiraServiceManagementClient("http://127.0.0.1:1", "k"), console_url)
    disp.enqueue_incident(
        {
            "incident_id": inc_id,
            "verdict": data["verdict"],
            "reasons": data["reasons"],
            "stage": "final",
        }
    )
    assert disp.flush() == 0
    disp.client = JiraServiceManagementClient(fake_alerts_url, "k")
    assert disp.flush() == 1


def test_s7_s8_missing_es_and_kibana_link(page: Page, console_url: str) -> None:
    """S7 & S8: Elasticsearch down renders Missing (never 0) and Kibana link includes run_id + time."""
    page.goto(f"{console_url}/incidents/inc-m1-seed7")
    error_row = page.get_by_role("row", name=re.compile("Error logs"))
    expect(error_row).to_contain_text("Missing")
    expect(error_row).to_contain_text("Elasticsearch did not answer")
    kibana_href = page.get_by_role("link", name="Open logs in Kibana").get_attribute("href")
    assert kibana_href is not None
    # Kibana reads the time range from _g and the query from _a; it ignores other parameters
    assert "_g=(time:(from:'2022-09-06T10:14:00Z',to:'2022-09-06T11:14:00Z'))" in kibana_href
    assert "_a=(query:(language:kuery,query:'run_id%3A" in kibana_href


def test_s9_s10_bad_release_and_system_silent_step(page: Page, console_url: str) -> None:
    """S9 & S10: Bad release timeline & System silent component inspector."""
    page.goto(f"{console_url}/incidents/inc-d1-release")
    expect(page.get_by_test_id("verdict")).to_contain_text("Bad release")

    page.goto(f"{console_url}/system")
    page.get_by_role("button", name=re.compile("Filebeat")).click()
    expect(page.locator("#insp-name")).to_have_text("Filebeat")


def test_s11_s12_replay_gate_good_and_harmful_fix(page: Page, console_url: str) -> None:
    """S11 & S12: Repair page shows PASS for H3 fix and FAIL for alert_limit shortcut."""
    page.goto(f"{console_url}/incidents/inc-m1-seed7/repair")
    expect(page.locator("#gate-title")).to_have_text("ATTACKER STILL CAUGHT")
    expect(page.get_by_role("link", name="Review the fix on GitHub")).to_be_visible()

    page.get_by_role("button", name=re.compile("Raise the alert limit")).click()
    expect(page.locator("#gate-title")).to_have_text("THIS HIDES THE ATTACKER")
    expect(page.get_by_test_id("gate-checks-table")).to_contain_text("FAIL")
