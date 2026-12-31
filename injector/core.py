"""Deterministic incident injector core and truth-table recording (F8, Stage 8)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import numpy as np

CURRENCIES: tuple[str, ...] = ("US Dollar", "Euro", "UK Pound", "Swiss Franc", "Yen")
FORMATS: tuple[str, ...] = ("Cheque", "Wire", "ACH", "Credit Card", "Cash")


@dataclass(frozen=True)
class TruthInjectionRecord:
    """Row written exclusively to truth.injections (never readable by services)."""

    injection_id: UUID
    cause: str
    variant: str
    severity: str
    started_at: datetime
    ended_at: datetime
    seed: int
    params: Mapping[str, object]


@dataclass(frozen=True)
class InjectedBatch:
    """Deterministic event stream + side-effect signals + hidden truth record."""

    truth: TruthInjectionRecord
    events: list[dict[str, object]]
    release_events: list[dict[str, object]] = field(default_factory=list)
    service_controls: Mapping[str, object] = field(default_factory=dict)
    attack_event_ids: frozenset[str] = frozenset()


def make_event_uuid(rng: np.random.Generator) -> str:
    """Generate a standard UUIDv4-formatted string using the passed Generator (no ID leak)."""
    raw = bytearray(rng.bytes(16))
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(UUID(bytes=bytes(raw)))


def make_normal_event(
    rng: np.random.Generator,
    event_time: datetime,
    from_account: str | None = None,
    to_account: str | None = None,
    amount: Decimal | None = None,
    pay_format: str | None = None,
    pay_currency: str | None = None,
) -> dict[str, object]:
    """Generate a baseline synthetic payment matching the HI-Small schema."""
    f_bank = f"{int(rng.integers(10, 999)):03d}"
    t_bank = f"{int(rng.integers(10, 999)):03d}"
    f_acct = from_account or f"{int(rng.integers(100000000, 999999999))}"
    t_acct = to_account or f"{int(rng.integers(100000000, 999999999))}"
    amt = amount or Decimal(f"{float(rng.lognormal(mean=7.2, sigma=1.1)):.2f}")
    curr = pay_currency or str(CURRENCIES[int(rng.integers(0, len(CURRENCIES)))])
    fmt = pay_format or str(FORMATS[int(rng.integers(0, len(FORMATS)))])

    return {
        "event_id": make_event_uuid(rng),
        "schema_version": 1,
        "event_time": event_time.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "from_bank": f_bank,
        "from_account": f_acct,
        "to_bank": t_bank,
        "to_account": t_acct,
        "amount_paid": f"{amt:.2f}",
        "pay_currency": curr,
        "amount_received": f"{amt:.2f}",
        "receiving_currency": curr,
        "pay_format": fmt,
    }


def build_background_stream(
    rng: np.random.Generator,
    started_at: datetime,
    duration_minutes: int = 60,
    events_per_minute: int = 20,
) -> list[dict[str, object]]:
    """Build deterministic background normal traffic over the target window."""
    events: list[dict[str, object]] = []
    for minute in range(duration_minutes):
        for sec_idx in range(events_per_minute):
            offset = timedelta(
                minutes=minute, seconds=int(sec_idx * (60 / max(events_per_minute, 1)))
            )
            events.append(make_normal_event(rng, started_at + offset))
    return events


def calm_alert_pairs(seed: int, started_at: datetime) -> list[tuple[str, str]]:
    """Account pairs from an earlier quiet hour, used as the calm history of a simulation."""
    rng = np.random.default_rng([seed, 1])
    quiet = build_background_stream(rng, started_at - timedelta(hours=2), events_per_minute=5)
    return [(str(ev["from_account"]), str(ev["to_account"])) for ev in quiet]


def write_injector_log(
    log_path: Path,
    truth: TruthInjectionRecord,
) -> None:
    """Write injector audit trail to a separate file NOT read by Filebeat (prevents leaks)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "wall_time": datetime.now(UTC).isoformat(),
        "injection_id": str(truth.injection_id),
        "cause": truth.cause,
        "variant": truth.variant,
        "severity": truth.severity,
        "seed": truth.seed,
        "started_at": truth.started_at.isoformat(),
        "ended_at": truth.ended_at.isoformat(),
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
