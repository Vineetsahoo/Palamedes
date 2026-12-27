"""Tests for messages that used to crash a worker for good, and for safe alert and PR delivery."""

from __future__ import annotations

import json
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg
import pytest

import services.validator.main as validator_main
from palamedes.schema import AdapterConfig, RepairProposal, validate_and_adapt_event
from services.common import JsonLogger
from services.common.bus import decode_json_message
from services.detector.handler import DetectorProcessor
from services.fixbot.github_client import GitHubAppPRClient
from services.fixbot.settings import FixbotSettings
from services.notifier.handler import JiraServiceManagementClient
from services.notifier.main import run_once_db_cycle
from services.sink.main import store_batch

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _event(**changes: object) -> dict[str, object]:
    return {
        "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
        "schema_version": 1,
        "event_time": "2022-09-06T10:14:00Z",
        "from_bank": "070",
        "from_account": "A",
        "to_bank": "1124",
        "to_account": "B",
        "amount_paid": "5.00",
        "pay_currency": "Euro",
        "amount_received": "5.00",
        "receiving_currency": "Euro",
        "pay_format": "Wire",
        **changes,
    }


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("event_time", "0001-01-01T00:00:00+14:00", "invalid_event_time"),
        ("event_time", "9999-12-31T23:59:59-14:00", "invalid_event_time"),
        ("schema_version", True, "unsupported_schema_version"),
        ("from_account", "A\x00", "invalid_text"),
        ("to_account", "\ud800", "invalid_text"),
        ("from_bank", "x" * 1000, "invalid_text"),
    ],
)
def test_values_no_later_step_can_store_are_rejected(
    field: str, value: object, reason: str
) -> None:
    result = validate_and_adapt_event(_event(**{field: value}), AdapterConfig(), NOW)
    assert result.rejected is not None
    assert (result.rejected.reason, result.rejected.field_name) == (reason, field)


def test_deeply_nested_json_is_wrapped_not_a_crash() -> None:
    message = decode_json_message(b'{"a":' * 100_000)
    assert len(message["unparseable_message"]) <= 10_000


def _validator_handler(monkeypatch: pytest.MonkeyPatch) -> Any:
    captured: dict[str, Any] = {}
    monkeypatch.setenv("PALAMEDES_LIVE", "1")
    monkeypatch.setattr(validator_main, "ShutdownFlag", lambda: SimpleNamespace(install=int))
    monkeypatch.setattr(validator_main, "run_kafka_worker", lambda **kw: captured.update(kw))
    validator_main.run()
    return captured["handler_fn"]


def test_rejected_messages_always_fit_into_the_dead_letter_topic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kafka refuses messages above 1 MB; JSON escaping makes a rejected message grow."""
    handler = _validator_handler(monkeypatch)
    ((topic, key, out),) = handler({"event_id": "\ud800" * 200, "junk": "é" * 400_000}, {})
    assert topic == "tx.dlq"
    assert out["reason"] == "unsupported_schema_version"
    assert len(json.dumps(out)) < 500_000
    assert len(key.encode("utf-8")) < 1000


class _LostConnection:
    def execute(self, _sql: str, _params: tuple[object, ...]) -> None:
        raise psycopg.OperationalError("server closed the connection")

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


def test_sink_stops_instead_of_skipping_rows_when_the_database_is_gone() -> None:
    with pytest.raises(psycopg.OperationalError):
        store_batch(_LostConnection(), [("tx.valid", _event())], JsonLogger("sink"))


def test_detector_state_file_is_replaced_in_one_step(tmp_path: Path) -> None:
    """A crash halfway through a plain write leaves broken JSON that stops every restart."""
    path = tmp_path / "state.json"
    path.write_text("old", encoding="utf-8")
    proc = DetectorProcessor.create_or_restore(None)
    proc.state_path = path
    with patch("os.replace", side_effect=OSError("crash")), pytest.raises(OSError):
        proc.save_state()
    assert path.read_text(encoding="utf-8") == "old"
    proc.save_state()
    assert json.loads(path.read_text(encoding="utf-8"))["n_t"] == proc.drift.snapshot().n_t


class _AlertDb:
    """Alert queue with one incident whose create and close are both waiting."""

    def __init__(self, actions: tuple[str, ...]) -> None:
        self.rows = [(str(uuid4()), action, {"alias": "x"}, 0) for action in actions]
        if len(actions) == 2:
            self.rows[1] = (self.rows[0][0], *self.rows[1][1:])
        self.sent: list[str] = []
        self.sent_sql: list[str] = []
        self.commits = 0
        self._rows: list[tuple[Any, ...]] = []

    def cursor(self) -> _AlertDb:
        return self

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self._rows = []
        if "WHERE sent_at IS NULL" in sql:
            self._rows = list(self.rows)
        elif "accepted_by IS NULL" in sql:
            self._rows = [(self.rows[0][0],)]
        elif "sent_at = %s" in sql:
            self.sent.append(params[3])
            self.sent_sql.append(sql)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def commit(self) -> None:
        self.commits += 1


def _client(**methods: Any) -> Any:
    base = {"create_or_update": lambda _p: 202, "close_alert": lambda _i: 202}
    return SimpleNamespace(**{**base, "get_status": lambda _i: None, **methods})


def test_alert_is_not_closed_before_it_was_created() -> None:
    def _down(_payload: object) -> int:
        raise urllib.error.URLError("timeout")

    db = _AlertDb(("create", "close"))
    run_once_db_cycle(db, _client(create_or_update=_down), JsonLogger("notifier"))
    assert db.sent == []


def test_alert_rows_are_not_locked_while_calling_the_alert_service() -> None:
    db = _AlertDb(("create", "create", "create"))
    commits_seen: list[int] = []

    def _create(_payload: object) -> int:
        commits_seen.append(db.commits)
        return 202

    run_once_db_cycle(db, _client(create_or_update=_create), JsonLogger("notifier"))
    assert commits_seen == [1, 2, 3]


def test_alert_changed_during_delivery_stays_queued() -> None:
    db = _AlertDb(("create",))
    run_once_db_cycle(db, _client(), JsonLogger("notifier"))
    assert "payload = %s::jsonb" in db.sent_sql[0]


def test_unreadable_status_answer_does_not_stop_the_notifier() -> None:
    def _html(_alias: str) -> None:
        raise ValueError("Expecting value: line 1 column 1")

    db = _AlertDb(("create",))
    assert run_once_db_cycle(db, _client(get_status=_html), JsonLogger("notifier")) == (1, 0)


def test_closing_an_alert_that_no_longer_exists_counts_as_closed() -> None:
    client = JiraServiceManagementClient("http://127.0.0.1:1", "k")
    gone = urllib.error.HTTPError("u", 404, "not found", None, None)  # type: ignore[arg-type]
    with patch("urllib.request.urlopen", side_effect=gone):
        assert client.close_alert("x") == 404


def test_fixbot_finds_the_pull_request_an_interrupted_attempt_opened() -> None:
    client = GitHubAppPRClient(repo="owner/palamedes", installation_token="tok-test")
    existing = {"html_url": "https://example.test/pull/7"}

    def _request(method: str, path: str, _body: Any = None) -> Any:
        if method == "POST" and path.endswith("/pulls"):
            raise urllib.error.HTTPError(path, 422, "already exists", None, None)  # type: ignore[arg-type]
        if method == "GET" and "/pulls?" in path:
            assert "head=owner:fix/h3" in path
            return [existing]
        return {"object": {"sha": "abc"}, "sha": "def"}

    proposal = RepairProposal(
        repair_id=uuid4(),
        incident_id=UUID("22222222-2222-2222-2222-222222222222"),
        template="H3",
        target_path="adapters/payments.yml",
        diff_summary="map field",
        file_changes={"adapters/payments.yml": "schema_version: 1\n"},
    )
    with patch.object(client, "_request", side_effect=_request):
        assert client.create_branch_and_pr(proposal, "fix/h3", "T", "B") == existing


def test_fixbot_never_sends_a_private_key_as_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app's private key can create tokens, so it must not leave this machine."""
    marker = "PRIVATE" + " KEY"
    monkeypatch.setenv("FIXBOT_APP_KEY", f"-----BEGIN RSA {marker}----- s3cret")
    with pytest.raises(ValueError, match="installation token") as caught:
        FixbotSettings()
    assert "s3cret" not in str(caught.value)
    assert FixbotSettings(fixbot_app_key="").fixbot_app_key == ""
