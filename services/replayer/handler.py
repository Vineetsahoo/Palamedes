"""Replayer handler: converts stored rows to tx.raw events, always stripping labels."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from decimal import Decimal

from palamedes.schema import parse_utc_timestamp, strip_forbidden_labels


def _first_present(row: Mapping[str, object], *names: str, default: str = "") -> object:
    """Return the first non-null column, keeping valid falsy values such as bank 0."""
    for name in names:
        value = row.get(name)
        if value is not None:
            return value
    return default


def _event_time_iso(value: object) -> str:
    """Format a stored timestamp as UTC; stored times without a zone are already UTC."""
    if isinstance(value, str):
        value = value.replace("/", "-")  # HI-Small CSV files use 2022/09/01 00:20
    parsed = parse_utc_timestamp(value)
    return parsed.isoformat().replace("+00:00", "Z") if parsed is not None else str(value)


def row_to_raw_event(row: Mapping[str, object]) -> dict[str, object]:
    """Convert a Parquet/CSV row into a canonical tx.raw event without Is Laundering."""
    cleaned = strip_forbidden_labels(row)
    evt_iso = _event_time_iso(cleaned.get("event_time") or cleaned.get("Timestamp"))
    event_id = cleaned.get("event_id") or str(uuid.uuid4())
    return {
        "event_id": str(event_id),
        "schema_version": int(cleaned.get("schema_version", 1)),
        "event_time": evt_iso,
        "from_bank": str(_first_present(cleaned, "from_bank", "From Bank")),
        "from_account": str(_first_present(cleaned, "from_account", "Account")),
        "to_bank": str(_first_present(cleaned, "to_bank", "To Bank")),
        "to_account": str(_first_present(cleaned, "to_account", "Account.1")),
        "amount_paid": str(
            Decimal(str(cleaned.get("amount_paid") or cleaned.get("Amount Paid") or "0.00"))
        ),
        "pay_currency": str(cleaned.get("pay_currency") or cleaned.get("Payment Currency") or ""),
        "amount_received": str(
            Decimal(str(cleaned.get("amount_received") or cleaned.get("Amount Received") or "0.00"))
        ),
        "receiving_currency": str(
            cleaned.get("receiving_currency") or cleaned.get("Receiving Currency") or ""
        ),
        "pay_format": str(cleaned.get("pay_format") or cleaned.get("Payment Format") or ""),
    }


def replay_in_order(
    events: Iterable[dict[str, object]],
    speed: float,
    emit: Callable[[dict[str, object]], None],
    sleep_fn: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> int:
    """Emit events in time order respecting simulated-to-wall speed multiplier (F1)."""
    count = 0
    prev_evt_ts: float | None = None
    prev_wall_ts = time.monotonic()

    for raw in events:
        if should_stop():
            break
        safe = strip_forbidden_labels(raw)
        ts_str = str(safe["event_time"]).replace("Z", "+00:00")
        evt_ts = datetime.fromisoformat(ts_str).timestamp()
        if prev_evt_ts is not None and speed > 0.0:
            sim_delta = max(0.0, evt_ts - prev_evt_ts)
            target_wall_delta = sim_delta / speed
            elapsed = time.monotonic() - prev_wall_ts
            if target_wall_delta > elapsed:
                sleep_fn(target_wall_delta - elapsed)
        emit(safe)
        prev_evt_ts = evt_ts
        prev_wall_ts = time.monotonic()
        count += 1
    return count
