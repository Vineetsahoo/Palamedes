"""Security and honesty tests for the console: browser attacks, limits, and failed writes."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from console.app import create_app
from console.live_repair import build
from console.store import MAX_SIMULATIONS, PalamedesConsoleStore
from palamedes.rollback import Fix, Version

LIVE_ID = "44444444-4444-4444-4444-444444444444"
SAMPLE = "/api/incidents/inc-m1-seed7"
T0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(repo_root=tmp_path), base_url="http://127.0.0.1:8080")


def test_other_websites_cannot_change_console_state(client: TestClient) -> None:
    for headers in (
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ):
        assert client.post(f"{SAMPLE}/close", headers=headers).status_code == 403, headers
    assert client.get(SAMPLE).json()["closed_at"] is None


def test_console_pages_and_scripts_can_change_state(client: TestClient) -> None:
    own = {"Origin": "http://127.0.0.1:8080", "Sec-Fetch-Site": "same-origin"}
    assert client.post(f"{SAMPLE}/close", headers=own).status_code == 200
    assert client.post(f"{SAMPLE}/close").status_code == 200  # curl and scripts send neither


def test_unknown_host_names_are_refused(client: TestClient) -> None:
    """DNS rebinding points an attacker's domain at 127.0.0.1; the Host header gives it away."""
    assert client.get("/api/incidents", headers={"Host": "evil.example"}).status_code == 400


def test_pages_send_security_headers_and_nonce_every_inline_script(client: TestClient) -> None:
    for page in ("/", "/incidents", "/incidents/inc-m1-seed7", "/system"):
        resp = client.get(page)
        policy = resp.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in policy
        assert "'unsafe-inline'" not in policy.split("script-src")[1].split(";")[0]
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["referrer-policy"] == "same-origin"
        nonce = re.search(r"'nonce-([^']+)'", policy)
        assert nonce is not None
        for tag in re.findall(r"<script[^>]*>", resp.text):
            assert "src=" in tag or f'nonce="{nonce.group(1)}"' in tag, page
    first, second = (client.get("/").headers["content-security-policy"] for _ in range(2))
    assert first != second


def test_input_sizes_and_component_names_are_limited(client: TestClient) -> None:
    assert client.post(f"{SAMPLE}/accept", json={"accepted_by": "x" * 5000}).status_code == 422
    assert client.post("/api/system/toggle?name=NotAComponent").status_code == 404
    assert client.post("/api/system/toggle?name=Validator").status_code == 200


def test_simulations_do_not_grow_memory_without_limit(tmp_path: Path) -> None:
    store = PalamedesConsoleStore(repo_root=tmp_path)
    samples = set(store.incidents)
    ids = [store.simulate_incident("A1", seed=1).incident_id for _ in range(MAX_SIMULATIONS + 3)]
    assert len(set(ids)) == len(ids)
    assert len(store.incidents) == len(samples) + MAX_SIMULATIONS
    assert samples <= set(store.incidents)
    assert ids[-1] in store.incidents
    assert ids[0] not in store.incident_meta


class _Cursor:
    def __init__(self, conn: _Conn) -> None:
        self.conn = conn

    def execute(self, sql: str, _params: tuple[Any, ...] = ()) -> None:
        self.conn.queries.append(sql)
        if self.conn.fail_writes and not sql.lstrip().startswith("SELECT"):
            raise psycopg.OperationalError("server closed the connection")

    def fetchall(self) -> list[tuple[Any, ...]]:
        if "ops.incidents" not in self.conn.queries[-1]:
            return self.conn.repairs if "ops.repairs" in self.conn.queries[-1] else []
        metrics = {"alert_rate_ratio": 5.0, "top_account_share": 0.8}
        row = (T0, None, "drift", "attack", "final", ["alert_rate_ratio"], ["scorer"], None, None)
        return [(f"{LIVE_ID[:-1]}{i}", *row, self.conn.sent_at, metrics) for i in range(3)]


class _Conn:
    def __init__(self, fail_writes: bool = False, sent_at: datetime | None = None) -> None:
        self.fail_writes = fail_writes
        self.sent_at = sent_at
        self.queries: list[str] = []
        self.repairs: list[tuple[Any, ...]] = []

    def cursor(self) -> _Cursor:
        return _Cursor(self)

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None


def _live_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, conn: _Conn) -> TestClient:
    monkeypatch.setattr(PalamedesConsoleStore, "_connect_pg", lambda _self: conn)
    return TestClient(create_app(repo_root=tmp_path), base_url="http://127.0.0.1")


@pytest.mark.parametrize(
    ("action", "body"),
    [("close", None), ("feedback", {"feedback": "wrong"}), ("accept", {"accepted_by": "You"})],
)
def test_failed_database_write_is_not_reported_as_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, action: str, body: dict[str, str] | None
) -> None:
    client = _live_client(monkeypatch, tmp_path, _Conn(fail_writes=True))
    url = f"/api/incidents/{LIVE_ID[:-1]}1"
    assert client.post(f"{url}/{action}", json=body).status_code == 503
    after = client.get(url).json()
    assert (after["closed_at"], after["feedback"], after["accepted_by"]) == (None, None, None)


def test_live_alert_status_tells_whether_the_alert_was_delivered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    url = f"/api/incidents/{LIVE_ID[:-1]}1"
    waiting = _live_client(monkeypatch, tmp_path, _Conn()).get(url).json()
    assert "not delivered yet" in waiting["alert_status_text"]
    sent = _live_client(monkeypatch, tmp_path, _Conn(sent_at=T0)).get(url).json()
    assert "sent once" in sent["alert_status_text"]


def test_live_incident_shows_no_invented_timeline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = _live_client(monkeypatch, tmp_path, _Conn())
    page = client.get(f"/incidents/{LIVE_ID[:-1]}1").text
    assert "No timeline stored" in page
    assert "10:14" not in page


def test_an_unreadable_fix_does_not_hide_the_incidents(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conn = _Conn()
    conn.repairs = [(f"{LIVE_ID[:-1]}0", "r-1", {"odd": 1}, *[None] * 9)]
    page = _live_client(monkeypatch, tmp_path, conn).get(f"/incidents/{LIVE_ID[:-1]}0").text
    assert "The stored fix cannot be read" in page
    assert "approve_fix.py" not in page


def test_loading_live_incidents_takes_three_queries_for_any_number_of_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conn = _Conn()
    _live_client(monkeypatch, tmp_path, conn)
    assert len(conn.queries) == 3  # incidents, repairs, sealed records


def test_kibana_link_filters_by_run_and_time(client: TestClient) -> None:
    page = client.get("/incidents/inc-m1-seed7").text
    link = re.search(r'href="(http://127.0.0.1:5601[^"]+)"', page)
    assert link is not None
    assert "_g=(time:(from:" in link.group(1).replace("&#39;", "'")
    assert "run_id" in link.group(1)
    assert "+00:00" not in link.group(1)


def test_the_repair_steps_show_utc_whatever_zone_the_database_uses() -> None:
    india = datetime(2027, 1, 1, 11, 47, 19, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    fix = Fix("i", "r2", Version("m1", 0.001), Version("m1", 0.14)).as_dict()
    row = ("i", "r", fix, india, None, None, None, None, None, None, None, 0)
    assert build(row).steps[0].at == "01 Jan 2027, 06:17:19 UTC"


def test_a_live_incident_shows_utc_whatever_zone_the_database_uses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    india = datetime(2027, 1, 1, 2, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    monkeypatch.setattr(f"{__name__}.T0", india)
    client = _live_client(monkeypatch, tmp_path, _Conn())
    assert "2026-12-31 21:00 UTC" in client.get("/incidents").text
    assert "2026-12-31T21:00:00Z" in client.get(f"/incidents/{LIVE_ID[:-1]}0").text
