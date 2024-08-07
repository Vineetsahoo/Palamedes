"""Unit tests for deterministic injector recipes, validator, sink, notifier, and PyFlink simulator."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from evaluation.train import train_and_save_model
from injector.mixed import inject_incident
from palamedes.schema import AdapterConfig, validate_and_adapt_event
from services.notifier.handler import AlertClient, AlertQueueDispatcher, build_alert
from services.sink.handler import write_transaction_idempotent
from services.validator.handler import ValidatorProcessor
from streaming.job import TwoSidedFlinkSimulator, run_hello_minute_counts


def test_injector_all_variants_deterministic_and_seeded() -> None:
    variants = [
        "A1",
        "A2",
        "A3",
        "A4",
        "R1",
        "R2",
        "R3",
        "P1",
        "P2",
        "P3",
        "P4",
        "P5",
        "P6",
        "P7",
        "P8",
        "D1",
        "D2",
        "D3",
        "D4",
        "M1",
        "M2",
        "M3",
    ]
    for var in variants:
        b1 = inject_incident(var, severity="medium", seed=7, log_path=None)
        b2 = inject_incident(var, severity="medium", seed=7, log_path=None)
        assert len(b1.events) == len(b2.events)
        assert [e["event_id"] for e in b1.events] == [e["event_id"] for e in b2.events]
        assert b1.truth.variant == var


def test_validator_routes_missing_account_to_dlq_and_counts_duplicates() -> None:
    proc = ValidatorProcessor(AdapterConfig(accepted_schema_versions=(1,)))
    bad = {
        "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
        "schema_version": 1,
        "event_time": "2022-09-06T10:14:00Z",
        "from_bank": "070",
        "from_account": "",
        "to_bank": "1124",
        "to_account": "800825340",
        "amount_paid": "100.00",
        "pay_currency": "US Dollar",
        "amount_received": "100.00",
        "receiving_currency": "US Dollar",
        "pay_format": "Wire",
    }
    topic, payload = proc.process_one(bad, datetime.now(UTC))
    assert topic == "tx.dlq"
    assert payload["field_name"] == "from_account"

    good = dict(bad, from_account="100428660")
    t1, _ = proc.process_one(good, datetime.now(UTC))
    t2, _ = proc.process_one(good, datetime.now(UTC))
    assert t1 == "tx.valid"
    assert t2 == "tx.dlq"
    assert proc.duplicate_count == 1


class _FakeConn:
    def __init__(self) -> None:
        self.rows: dict[object, tuple[object, ...]] = {}
        self.commits = 0

    def execute(self, _sql: str, params: tuple[object, ...]) -> None:
        if params[0] not in self.rows:
            self.rows[params[0]] = params

    def commit(self) -> None:
        self.commits += 1


def test_sink_idempotent_writes() -> None:
    conn = _FakeConn()
    ev = {
        "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
        "event_time": "2022-09-06T10:14:00Z",
        "from_bank": "070",
        "from_account": "100428660",
        "to_bank": "1124",
        "to_account": "800825340",
        "amount_paid": "100.00",
        "pay_currency": "US Dollar",
        "amount_received": "100.00",
        "receiving_currency": "US Dollar",
        "pay_format": "Wire",
    }
    write_transaction_idempotent(conn, ev)
    write_transaction_idempotent(conn, ev)
    assert len(conn.rows) == 1
    assert conn.commits == 2


class _FlakyAlertClient(AlertClient):
    def __init__(self) -> None:
        self.down = True
        self.sent: dict[str, dict[str, object]] = {}

    def create_or_update(self, alert: dict[str, object]) -> int:  # type: ignore[override]
        if self.down:
            raise ConnectionError("JSM unavailable")
        self.sent[str(alert["alias"])] = dict(alert)
        return 202

    def close_alert(self, alias: str) -> int:
        if alias in self.sent:
            self.sent[alias]["status"] = "closed"
        return 202

    def get_status(self, alias: str) -> dict[str, object] | None:
        return self.sent.get(alias)


def test_notifier_dedup_outage_retry_and_close() -> None:
    client = _FlakyAlertClient()
    disp = AlertQueueDispatcher(client, "http://127.0.0.1:8080")
    inc = {
        "incident_id": "inc-123",
        "verdict": "pipeline_fault_and_possible_attack",
        "reasons": ["invalid_rate"],
        "stage": "preliminary",
    }
    alert_payload = build_alert(inc, "http://127.0.0.1:8080")
    assert alert_payload["priority"] == "P1"

    disp.enqueue_incident(inc)
    assert disp.flush() == 0  # Outage delays, does not drop

    client.down = False
    disp.enqueue_incident({**inc, "stage": "final"})
    disp.enqueue_incident({**inc, "stage": "final"})
    assert disp.flush() == 1
    assert len(client.sent) == 1

    disp.enqueue_close("inc-123")
    disp.flush()
    assert client.sent["inc-123"]["status"] == "closed"


def test_pyflink_two_sided_simulator_matches_counts(tmp_path: Path) -> None:
    model, _ = train_and_save_model(model_dir=tmp_path / "models", seed=42)
    batch = inject_incident("A1", severity="easy", seed=5, log_path=None)
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    now_wall = datetime(2026, 1, 1, tzinfo=UTC)
    events = [
        res.event
        for r in batch.events
        if (res := validate_and_adapt_event(r, adapter, now_wall)).event is not None
    ]

    sim = TwoSidedFlinkSimulator()
    out = sim.process_events(events, model)
    assert len(out) == len(events)
    counts = run_hello_minute_counts(events)
    assert sum(counts.values()) == len(events)


def test_live_classifier_notifier_fixbot_and_console_export_flow(tmp_path: Path) -> None:
    from datetime import timedelta
    from uuid import UUID

    from fastapi.testclient import TestClient

    from console.app import create_app
    from palamedes.evidence import RawWindowSignals, build_evidence_record
    from palamedes.schema import IncidentRecord
    from services.classifier.main import persist_window_and_incident
    from services.common import JsonLogger
    from services.fixbot.main import process_incident_for_fix
    from services.fixbot.settings import FixbotSettings
    from services.notifier.main import run_once_db_cycle

    class _FakeDbCursor:
        def __init__(self) -> None:
            self.alerts: dict[tuple[str, str], dict[str, object]] = {}
            self.evidence: dict[str, dict[str, object]] = {}
            self.repairs: dict[str, dict[str, object]] = {}
            self._rows: list[tuple[object, ...]] = []

        def execute(self, sql: str, params: tuple[object, ...] = ()) -> None:
            import json

            if "INSERT INTO ops.incidents" in sql:
                return
            if "INSERT INTO ops.alert_queue" in sql:
                self.alerts[(str(params[0]), str(params[1]))] = {
                    "payload": json.loads(str(params[2])),
                    "attempts": 0,
                    "sent_at": None,
                    "accepted_by": None,
                }
            elif "INSERT INTO ops.evidence" in sql:
                self.evidence[str(params[2])] = json.loads(str(params[3]))
            elif "FROM ops.alert_queue WHERE sent_at IS NULL" in sql:
                self._rows = [
                    (inc_id, action, row["payload"], row["attempts"])
                    for (inc_id, action), row in self.alerts.items()
                    if row["sent_at"] is None
                ]
            elif "UPDATE ops.alert_queue SET attempts" in sql and "sent_at" in sql:
                key = (str(params[2]), str(params[3]))
                self.alerts[key]["attempts"] = params[0]
                self.alerts[key]["sent_at"] = params[1]
            elif "FROM ops.alert_queue" in sql and "accepted_by IS NULL" in sql:
                self._rows = [
                    (inc_id,)
                    for (inc_id, action), row in self.alerts.items()
                    if action == "create"
                    and row["sent_at"] is not None
                    and row["accepted_by"] is None
                ]
            elif "FROM ops.evidence WHERE incident_id" in sql:
                ev = self.evidence.get(str(params[0]))
                self._rows = [(ev,)] if ev else []
            elif "INSERT INTO ops.repairs" in sql:
                self.repairs[str(params[0])] = {
                    "incident_id": params[1],
                    "template": params[2],
                    "pull_request": params[3],
                }

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

        def fetchone(self) -> tuple[object, ...] | None:
            return self._rows[0] if self._rows else None

    class _FakeDbConn:
        def __init__(self) -> None:
            self.cur = _FakeDbCursor()
            self.commits = 0

        def cursor(self) -> _FakeDbCursor:
            return self.cur

        def commit(self) -> None:
            self.commits += 1

    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    ev = build_evidence_record(
        RawWindowSignals(
            window_start=t0,
            window_end=t0 + timedelta(hours=1),
            score_jsd=0.2,
            alerts_count=40,
            payments_count=200,
            normal_alert_rate=0.01,
            normal_volume=200.0,
            mix_jsd=0.1,
            top_10_accounts_alerts=25,
            invalid_count=30,
            duplicate_count=0,
            total_raw_count=230,
            current_lag=1.0,
            normal_lag=1.0,
            error_count=1,
            normal_error_count=1.0,
            dbt_failed=1,
            release_recent=0,
            missing_signal=0,
            alerts_removed=0.0,
            source_failures={},
        )
    )
    inc_uuid = UUID("11111111-1111-1111-1111-111111111111")
    inc = IncidentRecord(
        incident_id=inc_uuid,
        opened_at=t0,
        closed_at=None,
        trigger="invalid_rate",
        verdict="pipeline_fault_and_possible_attack",
        stage="final",
        confidence=0.95,
        reasons=("invalid_rate", "top_account_share"),
        failing_steps=("validator",),
    )

    conn = _FakeDbConn()
    persist_window_and_incident(conn, ev, inc, "http://127.0.0.1:8080")
    assert (str(inc_uuid), "create") in conn.cur.alerts

    client = _FlakyAlertClient()
    client.down = False
    logger = JsonLogger("notifier", run_id="r-test")
    delivered, _ = run_once_db_cycle(conn, client, logger)  # type: ignore[arg-type]
    assert delivered == 1

    # Fixbot proposes H3 for renamed field without touching live repo
    (tmp_path / "adapters").mkdir()
    (tmp_path / "adapters" / "payments.yml").write_text(
        'field_aliases:\n  pay_currency:\n    - "pay_currency"\n', encoding="utf-8"
    )
    repair_id = process_incident_for_fix(
        conn,
        {
            "incident_id": str(inc_uuid),
            "verdict": inc.verdict,
            "stage": "final",
            "reasons": list(inc.reasons),
            "failing_steps": list(inc.failing_steps),
        },
        FixbotSettings(repo_root=tmp_path),
        logger,
    )
    assert repair_id is not None and repair_id in conn.cur.repairs

    # Console export-pack endpoint creates pack.json inside tmp_path/packs
    app = create_app(repo_root=tmp_path)
    tc = TestClient(app)
    resp = tc.post("/api/incidents/inc-m1-seed7/export-pack")
    assert resp.status_code == 200
    assert (tmp_path / "packs" / "inc-m1-seed7" / "pack.json").exists()

    # Simulated incidents resolve distinct approved repair templates uniformly
    store = app.state.store
    for inc_type, expected_tpl in (("D1", "H1"), ("P2", "H4"), ("P3", "H5"), ("P4", "H3")):
        sim_view = store.simulate_incident(inc_type, severity="medium", seed=7)
        if sim_view.repair is not None:
            assert sim_view.repair["template"] == expected_tpl

    # Classifier Elasticsearch query handles missing vs connected cleanly
    import io
    import json as _json
    from unittest.mock import patch

    from services.classifier.main import query_elasticsearch_errors

    assert query_elasticsearch_errors("", t0, t0 + timedelta(hours=1)) == (
        None,
        "elasticsearch_not_configured",
    )
    assert query_elasticsearch_errors("http://127.0.0.1:1", t0, t0 + timedelta(hours=1)) == (
        None,
        "elasticsearch_down",
    )

    with patch(
        "urllib.request.urlopen",
        return_value=io.BytesIO(_json.dumps({"hits": {"total": {"value": 7}}}).encode("utf-8")),
    ):
        assert query_elasticsearch_errors("http://127.0.0.1:9200", t0, t0 + timedelta(hours=1)) == (
            7,
            None,
        )
