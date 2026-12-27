"""The console must never show a number, link, or result that was not really there."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import console.store as store_module
from console.app import create_app
from palamedes.evidence import RawWindowSignals, build_evidence_record


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(repo_root=tmp_path), base_url="http://127.0.0.1:8080")


def test_top_account_alerts_never_exceed_all_alerts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[RawWindowSignals] = []

    def _capture(signals: RawWindowSignals) -> Any:
        seen.append(signals)
        return build_evidence_record(signals)

    store = store_module.PalamedesConsoleStore(repo_root=tmp_path)
    monkeypatch.setattr(store_module, "build_evidence_record", _capture)
    for recipe in ("A1", "A2", "A3", "A4", "M1"):
        assert "attack" in store.simulate_incident(recipe).verdict
    for signals in seen:
        assert signals.top_10_accounts_alerts is not None
        assert signals.top_10_accounts_alerts <= signals.alerts_count


def test_replay_page_does_not_recommend_a_fix_the_gate_refused(client: TestClient) -> None:
    refused = client.post("/api/simulate", json={"incident_type": "D1"}).json()
    page = client.get(refused["repair_url"]).text
    body = page.split("<script")[0]
    assert "may be merged once you approve" not in body
    assert "GATE REFUSED THIS FIX" in body
    passed = client.get("/incidents/inc-m1-seed7/repair").text.split("<script")[0]
    assert "ATTACKER STILL CAUGHT" in passed


def test_sample_repairs_do_not_link_to_a_strangers_repository(client: TestClient) -> None:
    assert "github.com/palamedes/" not in client.get("/incidents/inc-m1-seed7/repair").text


def test_system_page_says_its_numbers_are_samples(client: TestClient) -> None:
    assert "sample values" in client.get("/system").text


def test_closing_twice_keeps_the_first_time(client: TestClient) -> None:
    url = "/api/incidents/inc-r3-payday"
    before = client.get(url).json()["closed_at"]
    assert client.post(f"{url}/close").json()["closed_at"] == before


def test_export_does_not_reveal_the_server_folder(client: TestClient, tmp_path: Path) -> None:
    path = client.post("/api/incidents/inc-m1-seed7/export-pack").json()["path"]
    assert path == "packs/inc-m1-seed7"
    assert (tmp_path / path / "pack.json").exists()


@pytest.mark.parametrize("seed", [2**32, 10**400], ids=["33-bit", "401-digits"])
def test_absurd_seeds_are_refused(client: TestClient, seed: int) -> None:
    body = f'{{"incident_type": "A1", "seed": {seed}}}'
    headers = {"content-type": "application/json"}
    assert client.post("/api/simulate", content=body, headers=headers).status_code in (400, 422)


def test_generated_api_pages_are_off(client: TestClient) -> None:
    """They load scripts from another website and list every route."""
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
