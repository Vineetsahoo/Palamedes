"""Shared structured JSON logging, SIGTERM lifecycle, and config helpers for services."""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import sys
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import yaml

from palamedes.schema import AdapterConfig, UnitConversionRule, parse_utc_timestamp

ALLOWED_LOG_FIELDS: tuple[str, ...] = (
    "ts",
    "event_time",
    "service",
    "level",
    "run_id",
    "event_type",
    "message",
)


MAX_LOG_BYTES = 50_000_000


def _open_log_file(service: str) -> RotatingFileHandler | None:
    """Open <PALAMEDES_LOG_DIR>/<service>.jsonl for Filebeat, or None when there is no such folder."""
    folder = os.environ.get("PALAMEDES_LOG_DIR")
    if not folder:
        return None
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        return RotatingFileHandler(
            Path(folder) / f"{service}.jsonl",
            maxBytes=MAX_LOG_BYTES,
            backupCount=1,
            encoding="utf-8",
        )
    except OSError as exc:
        sys.stderr.write(f"Log file for {service} is not writable: {exc}\n")
        return None


class JsonLogger:
    """Writes one JSON object per line to stdout, and to a file when PALAMEDES_LOG_DIR is set."""

    def __init__(self, service: str, run_id: str | None = None) -> None:
        self.service = service
        self.run_id = run_id or os.environ.get("PALAMEDES_RUN_ID", f"r-{uuid.uuid4().hex[:12]}")
        self._file = _open_log_file(service)

    def close(self) -> None:
        if self._file is not None:
            self._file.close()

    def log(
        self,
        level: str,
        event_type: str,
        message: str,
        event_time: datetime | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Emit one structured JSON log record to stdout and return it."""
        record: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "event_time": (
                event_time.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if event_time is not None
                else None
            ),
            "service": self.service,
            "level": level,
            "run_id": self.run_id,
            "event_type": event_type,
            "message": message,
        }
        for key, value in extra.items():
            if key not in record and key != "is_laundering":
                record[key] = value
        line = json.dumps(record, default=str)
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        if self._file is not None:
            self._file.handle(logging.makeLogRecord({"msg": line}))
        return record


class ShutdownFlag:
    """Graceful SIGTERM/SIGINT flag for service consumer loops."""

    def __init__(self) -> None:
        self.stop_requested = False

    def install(self) -> None:
        """Register signal handlers to finish the current event and exit cleanly."""

        def _handle(_signum: int, _frame: object) -> None:
            self.stop_requested = True

        signal.signal(signal.SIGTERM, _handle)
        signal.signal(signal.SIGINT, _handle)


def load_yaml_config(path: Path) -> dict[str, Any]:
    """Load a YAML configuration file safely."""
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return dict(loaded) if isinstance(loaded, Mapping) else {}


def load_adapter_config(path: Path) -> AdapterConfig:
    """Parse adapters/payments.yml into a pure AdapterConfig dataclass."""
    raw = load_yaml_config(path)
    aliases_raw = raw.get("field_aliases", {})
    field_aliases = {
        str(k): tuple(str(v) for v in vals)
        for k, vals in aliases_raw.items()
        if isinstance(vals, list)
    }

    conversions: list[UnitConversionRule] = []
    for item in raw.get("unit_conversions", []):
        if not isinstance(item, Mapping):
            continue
        start_dt = parse_utc_timestamp(item.get("start_time"))
        end_dt = parse_utc_timestamp(item.get("end_time"))
        mult_raw = item.get("multiplier")
        if start_dt is not None and end_dt is not None and mult_raw is not None:
            from decimal import Decimal

            conversions.append(
                UnitConversionRule(
                    start_time=start_dt,
                    end_time=end_dt,
                    multiplier=Decimal(str(mult_raw)),
                    field_name=str(item.get("field_name", "amount_paid")),
                )
            )

    return AdapterConfig(
        accepted_schema_versions=tuple(int(v) for v in raw.get("accepted_schema_versions", [1])),
        field_aliases=field_aliases,
        unit_conversions=tuple(conversions),
        content_dedup_enabled=bool(raw.get("content_dedup_enabled", False)),
        allowed_currencies=frozenset(str(c) for c in raw.get("allowed_currencies", [])),
        allowed_formats=frozenset(str(f) for f in raw.get("allowed_formats", [])),
    )


def build_trace_headers(trace_id: str | None = None, sample_rate: float = 0.01) -> dict[str, str]:
    """Create W3C traceparent header for Kafka messages with sampling support (F15)."""
    # Headers come from outside the service, so anything but a W3C trace id is replaced.
    valid = trace_id is not None and re.fullmatch(r"[0-9a-f]{32}", trace_id) is not None
    tid = trace_id if trace_id is not None and valid else uuid.uuid4().hex
    span_id = uuid.uuid4().hex[:16]
    sampled = "01" if (int(tid[:4], 16) / 65535.0) <= sample_rate else "00"
    return {"traceparent": f"00-{tid}-{span_id}-{sampled}", "x-trace-id": tid}
