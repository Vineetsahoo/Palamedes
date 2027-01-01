"""Regression tests for the live service loops, using in-memory Kafka and PostgreSQL fakes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest

from palamedes.evidence import count_alerts_touching_top_accounts
from palamedes.schema import RepairProposal
from services.common import JsonLogger, build_trace_headers
from services.common.bus import decode_json_message
from services.fixbot.github_client import GitHubAppPRClient
from services.fixbot.main import process_incident_for_fix
from services.fixbot.settings import FixbotSettings
from services.replayer.handler import replay_in_order, row_to_raw_event
from services.validator.handler import ValidatorProcessor

INCIDENT_ID = "22222222-2222-2222-2222-222222222222"


class _FakeDb:
    """Records writes and answers the few queries the classifier issues."""

    def __init__(self, open_incident: tuple[Any, ...] | None = None) -> None:
        self.open_incident = open_incident
        self.closed_at: datetime | None = None
        self.dbt_row: tuple[Any, ...] | None = None
        self.incidents: list[dict[str, Any]] = []
        self.alerts: list[tuple[str, str]] = []
        self.metrics: list[dict[str, Any]] = []
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.commits = 0
        self.calm_rows: list[tuple[Any, ...]] = []
        self._row: tuple[Any, ...] | None = None

    def cursor(self) -> _FakeDb:
        return self

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self.queries.append((sql, params))
        self._row = None
        if "INSERT INTO ops.incidents" in sql:
            self.incidents.append(
                {"incident_id": params[0], "closed_at": params[2], "verdict": params[4]}
            )
        elif "INSERT INTO ops.alert_queue" in sql:
            self.alerts.append((str(params[0]), str(params[1])))
        elif "INSERT INTO ops.evidence" in sql:
            self.metrics.append(json.loads(params[3]))
        elif "FROM ops.dbt_runs" in sql:
            self._row = self.dbt_row
        elif "FROM ops.releases" in sql:
            self._row = (0,)
        elif "SELECT closed_at FROM ops.incidents" in sql:
            self._row = (self.closed_at,)
        elif "WHERE closed_at IS NULL" in sql:
            self._row = self.open_incident

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.calm_rows

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        return None


class _FakeConsumer:
    def __init__(self, messages: list[tuple[str, dict[str, Any]]], flag: Any, db: _FakeDb) -> None:
        self.messages = messages
        self.flag = flag
        self.db = db
        self.windows_saved_at_commit: list[int] = []

    def __iter__(self) -> Iterator[Any]:
        for topic, value in self.messages:
            yield SimpleNamespace(topic=topic, value=value)
        self.flag.stop_requested = True

    def commit(self) -> None:
        self.windows_saved_at_commit.append(len(self.db.metrics))

    def close(self) -> None:
        return None


class _FakeProducer:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, _topic: str, **kwargs: Any) -> None:
        self.sent.append(kwargs["value"])

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None


def _run_classifier(
    monkeypatch: pytest.MonkeyPatch,
    messages: list[tuple[str, dict[str, Any]]],
    db: _FakeDb,
    window_events: int,
) -> _FakeConsumer:
    import services.classifier.main as classifier_main

    flag = SimpleNamespace(stop_requested=False, install=lambda: None)
    consumer = _FakeConsumer(messages, flag, db)
    monkeypatch.setenv("PALAMEDES_LIVE", "1")
    monkeypatch.setenv("PALAMEDES_WINDOW_EVENTS", str(window_events))
    monkeypatch.delenv("ELASTICSEARCH_URL", raising=False)
    monkeypatch.setattr(classifier_main, "ShutdownFlag", lambda: flag)
    monkeypatch.setattr(classifier_main, "open_postgres_connection", lambda _url: db)
    monkeypatch.setattr(classifier_main, "create_kafka_consumer", lambda *_a, **_k: consumer)
    monkeypatch.setattr(classifier_main, "create_kafka_producer", lambda _bs: _FakeProducer())
    classifier_main.run()
    return consumer


def _attack_during_fault(events: int = 200) -> list[tuple[str, dict[str, Any]]]:
    """60 alerts that all leave one hub account, hidden behind 20% invalid events."""
    messages: list[tuple[str, dict[str, Any]]] = [
        (
            "tx.scored",
            {
                "event_id": str(uuid4()),
                "is_alert": True,
                "from_account": "HUB",
                "to_account": f"MULE{i}",
            },
        )
        for i in range(60)
    ]
    messages += [("tx.valid", {})] * (events * 8 // 10)
    messages += [("tx.dlq", {"reason": "missing_currency"})] * (events * 2 // 10)
    return messages


def test_top_account_count_is_alerts_touching_the_ten_busiest_accounts() -> None:
    hub = [("HUB", f"M{i}") for i in range(30)]
    spread = [(f"A{i}", f"B{i}") for i in range(30)]
    assert count_alerts_touching_top_accounts(hub) == 30
    # Ten accounts are at most ten of 30 alerts, so a spread window stays unconcentrated.
    assert count_alerts_touching_top_accounts(spread) <= 10
    assert count_alerts_touching_top_accounts([]) == 0


def test_live_classifier_reports_attack_concentrated_in_one_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDb()
    _run_classifier(monkeypatch, _attack_during_fault(), db, window_events=200)
    assert db.metrics[0]["top_account_share"] == 1.0
    assert db.incidents[0]["verdict"] == "pipeline_fault_and_possible_attack"


def test_live_classifier_marks_unmeasured_signals_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDb()
    _run_classifier(monkeypatch, _attack_during_fault(), db, window_events=200)
    for name in ("mix_jsd", "lag_ratio", "missing_signal", "alerts_removed"):
        assert db.metrics[0][name] is None, name
        assert name in db.metrics[0]["unavailable"]


def test_live_classifier_commits_offsets_only_after_the_window_is_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDb()
    messages = _attack_during_fault() + [("tx.valid", {})] * 50
    consumer = _run_classifier(monkeypatch, messages, db, window_events=200)
    assert consumer.windows_saved_at_commit == [1]


def test_live_classifier_uses_configured_release_lookback(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDb()
    _run_classifier(monkeypatch, _attack_during_fault(), db, window_events=200)
    release_params = [p for sql, p in db.queries if "FROM ops.releases" in sql]
    assert release_params == [(2,)]


def test_live_classifier_ignores_dbt_runs_older_than_the_incident(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import services.classifier.main as classifier_main

    db = _FakeDb()
    since = datetime(2026, 1, 1, 12, tzinfo=UTC)
    db.dbt_row = (0, since - timedelta(hours=3))
    assert classifier_main._query_dbt_and_releases(db, since, 2) == (0, False, 0)
    db.dbt_row = (2, since + timedelta(minutes=1))
    assert classifier_main._query_dbt_and_releases(db, since, 2) == (2, True, 0)
    _ = monkeypatch


def _open_attack_row() -> tuple[Any, ...]:
    opened = datetime.now(UTC) - timedelta(minutes=10)
    return (
        INCIDENT_ID,
        opened,
        "drift",
        "attack",
        "preliminary",
        None,
        ["alert_rate_ratio"],
        ["scorer"],
        None,
    )


def test_live_classifier_continues_the_open_incident_after_a_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDb(open_incident=_open_attack_row())
    _run_classifier(monkeypatch, _attack_during_fault(), db, window_events=200)
    assert {row["incident_id"] for row in db.incidents} == {INCIDENT_ID}


def test_analyst_close_in_console_closes_the_attack_and_its_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDb(open_incident=_open_attack_row())
    db.closed_at = datetime.now(UTC)
    _run_classifier(monkeypatch, [("tx.valid", {})] * 200, db, window_events=200)
    assert db.incidents[-1]["closed_at"] == db.closed_at
    assert "attack" in db.incidents[-1]["verdict"]
    assert (INCIDENT_ID, "close") in db.alerts


def test_changed_alert_payload_is_queued_for_delivery_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDb()
    _run_classifier(monkeypatch, _attack_during_fault(), db, window_events=200)
    sql = next(q for q, _ in db.queries if "INSERT INTO ops.alert_queue" in q)
    assert "sent_at = CASE" in sql
    incident_sql = next(q for q, _ in db.queries if "INSERT INTO ops.incidents" in q)
    assert "COALESCE(EXCLUDED.closed_at, ops.incidents.closed_at)" in incident_sql


def test_malformed_kafka_message_goes_to_dlq_instead_of_crashing() -> None:
    from services.common import load_adapter_config

    proc = ValidatorProcessor(load_adapter_config(Path("adapters/payments.yml")))
    for raw in (b"{not json", b"\xff\xfe", b"[1, 2]"):
        topic, out = proc.process_one(decode_json_message(raw))
        assert topic == "tx.dlq"
        assert out["raw_payload"]


def test_invalid_incoming_trace_id_is_replaced() -> None:
    headers = build_trace_headers(trace_id="not-a-hex-trace")
    assert len(headers["x-trace-id"]) == 32
    int(headers["x-trace-id"], 16)
    good = "0af7651916cd43dd8448eb211c80319c"
    assert build_trace_headers(trace_id=good)["x-trace-id"] == good


def test_replayer_reads_naive_and_kaggle_timestamps_as_utc() -> None:
    class _LocalDatetime(datetime):
        """A naive datetime on a machine whose local zone is UTC+05:30."""

        def astimezone(self, tz: Any = None) -> datetime:
            base = datetime(self.year, self.month, self.day, self.hour, self.minute)
            if self.tzinfo is None:
                base = base.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
            return base.astimezone(tz)

    naive = row_to_raw_event({"Timestamp": _LocalDatetime(2022, 9, 1, 0, 20)})
    assert naive["event_time"] == "2022-09-01T00:20:00Z"
    kaggle = row_to_raw_event({"Timestamp": "2022/09/01 00:20"})
    assert kaggle["event_time"] == "2022-09-01T00:20:00Z"


def test_replayer_keeps_bank_number_zero() -> None:
    assert row_to_raw_event({"Timestamp": "2022/09/01 00:20", "From Bank": 0})["from_bank"] == "0"


def test_replayer_stops_on_shutdown_request() -> None:
    sent: list[dict[str, object]] = []
    events = ({"event_time": "2022-09-01T00:00:00Z"} for _ in range(100))
    count = replay_in_order(events, speed=0.0, emit=sent.append, should_stop=lambda: len(sent) >= 3)
    assert count == len(sent) == 3


class _FixbotDb:
    def __init__(self) -> None:
        self.repairs: dict[str, str] = {}
        self._row: tuple[Any, ...] | None = None

    def cursor(self) -> _FixbotDb:
        return self

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self._row = None
        if "FROM ops.evidence" in sql:
            self._row = (
                {
                    "window_start": "2026-01-01T10:00:00+00:00",
                    "window_end": "2026-01-01T11:00:00+00:00",
                    "invalid_rate": 0.2,
                },
            )
        elif "FROM ops.repairs" in sql:
            url = self.repairs.get(str(params[0]))
            self._row = (url,) if url else None
        elif "INSERT INTO ops.repairs" in sql:
            self.repairs[str(params[0])] = str(params[3])

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


def test_fixbot_survives_github_outage_and_opens_one_pull_request() -> None:
    db = _FixbotDb()
    settings = FixbotSettings(github_repo="owner/palamedes", fixbot_app_key="test-token")
    logger = JsonLogger("fixbot", run_id="r-test")
    payload = {"incident_id": INCIDENT_ID, "verdict": "pipeline_fault"}
    target = "services.fixbot.main.GitHubAppPRClient.create_branch_and_pr"

    with patch(target, side_effect=urllib.error.URLError("down")):
        assert process_incident_for_fix(db, payload, settings, logger) is None
    assert db.repairs == {}

    with patch(target, return_value={"html_url": "https://example.test/pull/1"}) as create:
        first = process_incident_for_fix(db, payload, settings, logger)
        second = process_incident_for_fix(db, payload, settings, logger)
    assert first == second
    assert create.call_count == 1


def test_fixbot_client_reuses_branch_left_by_an_interrupted_attempt() -> None:
    client = GitHubAppPRClient(repo="owner/palamedes", installation_token="tok-test")
    calls: list[tuple[str, str]] = []

    def _request(method: str, path: str, body: Any = None) -> dict[str, object]:
        calls.append((method, path))
        if path.endswith("/git/refs"):
            raise urllib.error.HTTPError(path, 422, "Reference already exists", None, None)  # type: ignore[arg-type]
        if "/git/ref/" in path:
            return {"object": {"sha": "abc"}}
        if path.endswith("/pulls"):
            return {"html_url": "https://example.test/pull/1"}
        return {"sha": "def"}

    proposal = RepairProposal(
        repair_id=uuid4(),
        incident_id=UUID(INCIDENT_ID),
        template="H3",
        target_path="adapters/payments.yml",
        diff_summary="map field",
        file_changes={"adapters/payments.yml": "schema_version: 1\n"},
    )
    with patch.object(client, "_request", side_effect=_request):
        result = client.create_branch_and_pr(proposal, "fix/h3", "Title", "Body")
    assert result["html_url"] == "https://example.test/pull/1"


def test_watchdog_runs_as_a_plain_script() -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "DATABASE_URL")}
    env.pop("LAST_EVIDENCE_AT", None)
    proc = subprocess.run(
        [sys.executable, "scripts/watchdog.py"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_watchdog_reads_last_evidence_from_the_database() -> None:
    from scripts.watchdog import latest_evidence_at

    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    conn = SimpleNamespace(execute=lambda _sql: SimpleNamespace(fetchone=lambda: (stamp,)))
    assert latest_evidence_at(conn) == stamp


def _window(valid: int, scored: int, **extra: object) -> Any:
    from services.classifier.main import LiveWindow
    from services.classifier.settings import ClassifierSettings

    settings = ClassifierSettings()
    window = LiveWindow(started_at=datetime(2022, 9, 6, tzinfo=UTC), **extra)
    for _ in range(valid):
        window.add(settings.valid_topic, {}, settings)
    for _ in range(scored):
        window.add(settings.scored_topic, {"is_alert": False}, settings)
    return window.node_statuses(settings)["scorer"].state


def test_a_scorer_that_stopped_is_named_after_two_windows() -> None:
    """One empty window can be Kafka handing over the topics in turn; two mean it stopped."""
    assert _window(250, 250) == "normal"
    assert _window(250, 0) == "normal"
    assert _window(250, 0, scorer_was_quiet=True) == "silent"
    assert _window(250, 250, scorer_was_quiet=True) == "normal"


def test_shadow_scores_do_not_count_as_scorer_output() -> None:
    from services.classifier.main import LiveWindow
    from services.classifier.settings import ClassifierSettings

    settings = ClassifierSettings()
    window = LiveWindow(started_at=datetime(2022, 9, 6, tzinfo=UTC))
    window.add(settings.scored_topic, {"is_shadow": True}, settings)
    assert window.scored_count == 0
