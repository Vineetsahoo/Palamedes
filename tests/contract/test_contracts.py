"""Contract tests: pure core library isolation, no labels in live topics, log isolation."""

from __future__ import annotations

import ast
from pathlib import Path

from injector.mixed import inject_incident
from palamedes.schema import FORBIDDEN_LABEL_KEYS, AdapterConfig
from services.replayer.handler import row_to_raw_event
from services.validator.handler import ValidatorProcessor

FORBIDDEN_IMPORTS: frozenset[str] = frozenset(
    {
        "kafka",
        "confluent_kafka",
        "psycopg",
        "psycopg2",
        "sqlalchemy",
        "requests",
        "urllib",
        "httpx",
        "fastapi",
        "uvicorn",
    }
)


def test_core_library_has_no_io_or_network_imports() -> None:
    for py_file in Path("palamedes").glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_IMPORTS, f"Forbidden import {top} in {py_file}"
                    assert top != "os", f"os import forbidden in {py_file}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in FORBIDDEN_IMPORTS, f"Forbidden import {top} in {py_file}"
                assert top != "os", f"os import forbidden in {py_file}"
            elif isinstance(node, ast.Attribute):
                assert not (
                    isinstance(node.value, ast.Name)
                    and node.value.id == "datetime"
                    and node.attr == "now"
                ), f"datetime.now() forbidden in {py_file}"


def test_no_label_enters_raw_or_valid_topics() -> None:
    sample_row = {
        "Timestamp": "2022-09-06T10:14:00Z",
        "From Bank": "070",
        "Account": "100428660",
        "To Bank": "1124",
        "Account.1": "800825340",
        "Amount Paid": "389769.39",
        "Payment Currency": "US Dollar",
        "Amount Received": "389769.39",
        "Receiving Currency": "US Dollar",
        "Payment Format": "Cheque",
        "Is Laundering": 1,
    }
    raw_event = row_to_raw_event(sample_row)
    assert not any(k in raw_event for k in FORBIDDEN_LABEL_KEYS)

    # Even if an event attempts to smuggle Is Laundering, validator rejects it to DLQ
    proc = ValidatorProcessor(AdapterConfig(accepted_schema_versions=(1,)))
    topic, _ = proc.process_one({**raw_event, "Is Laundering": 1})
    assert topic == "tx.dlq"


def test_filebeat_excludes_injector_logs() -> None:
    fb_cfg = Path("elk/filebeat/filebeat.yml").read_text(encoding="utf-8")
    assert "injector" in fb_cfg
    batch = inject_incident("M1", seed=7, log_path=None)
    for ev in batch.events[:20]:
        assert "Is Laundering" not in ev
        assert "is_laundering" not in ev
