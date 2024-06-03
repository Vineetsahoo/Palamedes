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
