"""Pure event schemas, adapter field mapping, and validation rules."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

FORBIDDEN_LABEL_KEYS: frozenset[str] = frozenset(
    {"is_laundering", "Is Laundering", "isLaundering", "label"}
)

REQUIRED_TEXT_FIELDS: tuple[str, ...] = (
    "from_bank",
    "from_account",
    "to_bank",
    "to_account",
)

REQUIRED_CURRENCY_FIELDS: tuple[str, ...] = (
    "pay_currency",
    "receiving_currency",
)

# raw.transactions stores money as numeric(20,2), so larger amounts would block the sink.
AMOUNT_LIMIT = Decimal(10) ** 18
MAX_TEXT_LENGTH = 200


@dataclass(frozen=True)
class UnitConversionRule:
    """Time-bounded amount multiplier applied by adapter template H4."""

    start_time: datetime
    end_time: datetime
    multiplier: Decimal
    field_name: str = "amount_paid"


@dataclass(frozen=True)
class AdapterConfig:
    """Pure field mapping and validation config loaded from adapters/payments.yml."""

    accepted_schema_versions: tuple[int, ...] = (1,)
    field_aliases: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    unit_conversions: tuple[UnitConversionRule, ...] = ()
    content_dedup_enabled: bool = False
    allowed_currencies: frozenset[str] = frozenset()
    allowed_formats: frozenset[str] = frozenset()


@dataclass(frozen=True)
class TransactionEvent:
    """Validated payment event without any laundering label."""

    event_id: UUID
    schema_version: int
    event_time: datetime
    from_bank: str
    from_account: str
    to_bank: str
    to_account: str
    amount_paid: Decimal
    pay_currency: str
    amount_received: Decimal
    receiving_currency: str
    pay_format: str

    def content_fingerprint(self) -> str:
        """Return a deterministic content hash used for content-based deduplication."""
        payload = "|".join(
            [
                self.event_time.astimezone(UTC).isoformat(),
                self.from_bank,
                self.from_account,
                self.to_bank,
                self.to_account,
                str(self.amount_paid),
                self.pay_currency,
                str(self.amount_received),
                self.receiving_currency,
                self.pay_format,
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RejectedEvent:
    """Event routed to tx.dlq with structured rejection metadata."""

    raw_payload: Mapping[str, object]
    reason: str
    field_name: str
    rejected_at: datetime


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a single incoming raw payment dictionary."""

    event: TransactionEvent | None
    rejected: RejectedEvent | None
    is_duplicate: bool = False


@dataclass(frozen=True)
class ScoredEvent:
    """Fraud score emitted by the scorer for a valid payment."""

    event_id: UUID
    event_time: datetime
    from_account: str
    to_account: str
    score: float
    is_alert: bool
    model_version: str
    revision: int = 1
    is_shadow: bool = False


@dataclass(frozen=True)
class EvidenceRecord:
    """Single target-window evidence snapshot with explicit unknown tracking."""

    schema_version: int
    window_start: datetime
    window_end: datetime
    score_jsd: float | None
    alert_rate_ratio: float | None
    volume_ratio: float | None
    mix_jsd: float | None
    top_account_share: float | None
    invalid_rate: float | None
    duplicate_rate: float | None
    lag_ratio: float | None
    error_ratio: float | None
    dbt_failed: int | None
    release_recent: int
    missing_signal: int | None
    alerts_removed: float | None
    unavailable: Mapping[str, str] = field(default_factory=dict)
    # Second look after a confirmed bad release (version 4)
    alerts_left: int | None = None
    share_left: float | None = None
    share_left_chance: float | None = None
    # Alerts of the new version for each alert of the older one, same payments (version 5)
    release_growth: float | None = None
    # All alerts of the window: the largest linked group, its share, and what calm days reach by
    # chance (version 5)
    linked_count: int | None = None
    linked_share: float | None = None
    linked_chance: float | None = None


@dataclass(frozen=True)
class IncidentRecord:
    """Diagnosed incident state and verdict."""

    incident_id: UUID
    opened_at: datetime
    closed_at: datetime | None
    trigger: str
    verdict: str
    stage: str
    confidence: float | None
    reasons: tuple[str, ...]
    feedback: str | None = None
    failing_steps: tuple[str, ...] = ()


@dataclass(frozen=True)
class RepairProposal:
    """Structured repair proposal from the approved template catalogue H1-H7."""

    repair_id: UUID
    incident_id: UUID
    template: str
    target_path: str
    diff_summary: str
    file_changes: Mapping[str, str]


def parse_utc_timestamp(value: object) -> datetime | None:
    """Parse an ISO-8601 UTC timestamp string or datetime into UTC."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError, OverflowError:  # overflow: an offset moves year 1 or 9999 out of range
        return None


def _resolve_field(raw: Mapping[str, object], canonical: str, adapter: AdapterConfig) -> object:
    if canonical in raw:
        return raw[canonical]
    for alias in adapter.field_aliases.get(canonical, ()):
        if alias in raw:
            return raw[alias]
    return None


def _parse_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return None  # Floats lose cents; money must be text or Decimal
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            dec = Decimal(cleaned)
        except InvalidOperation:
            return None
        return dec if dec.is_finite() else None
    return None


def _apply_unit_conversion(
    amount: Decimal,
    field_name: str,
    event_time: datetime,
    rules: Sequence[UnitConversionRule],
) -> Decimal:
    updated = amount
    for rule in rules:
        if rule.field_name == field_name and rule.start_time <= event_time <= rule.end_time:
            updated = (updated * rule.multiplier).quantize(Decimal("0.01"))
    return updated


def _is_storable_text(value: str) -> bool:
    """PostgreSQL refuses NUL bytes and lone surrogates; names are never longer than the limit."""
    return len(value) <= MAX_TEXT_LENGTH and not any(
        ch == "\x00" or "\ud800" <= ch <= "\udfff" for ch in value
    )


def strip_forbidden_labels(raw: Mapping[str, object]) -> dict[str, object]:
    """Return a shallow copy of raw with any laundering label keys removed."""
    return {k: v for k, v in raw.items() if k not in FORBIDDEN_LABEL_KEYS}


def validate_and_adapt_event(
    raw_payload: Mapping[str, object],
    adapter: AdapterConfig,
    wall_time: datetime,
) -> ValidationResult:
    """Validate an incoming payment event and normalize aliased fields."""
    if wall_time.tzinfo is None:
        raise ValueError("wall_time must be timezone-aware UTC")

    for key in FORBIDDEN_LABEL_KEYS:
        if key in raw_payload:
            return ValidationResult(
                event=None,
                rejected=RejectedEvent(
                    raw_payload=strip_forbidden_labels(raw_payload),
                    reason="forbidden_label_present",
                    field_name=key,
                    rejected_at=wall_time.astimezone(UTC),
                ),
            )

    raw_version = _resolve_field(raw_payload, "schema_version", adapter)
    if (
        not isinstance(raw_version, int)
        or isinstance(raw_version, bool)
        or raw_version not in adapter.accepted_schema_versions
    ):
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="unsupported_schema_version",
                field_name="schema_version",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    raw_id = _resolve_field(raw_payload, "event_id", adapter)
    try:
        event_id = raw_id if isinstance(raw_id, UUID) else UUID(str(raw_id))
    except ValueError, TypeError:
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="invalid_event_id",
                field_name="event_id",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    event_time = parse_utc_timestamp(_resolve_field(raw_payload, "event_time", adapter))
    if event_time is None:
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="invalid_event_time",
                field_name="event_time",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    text_values: dict[str, str] = {}
    for field_name in REQUIRED_TEXT_FIELDS:
        val = _resolve_field(raw_payload, field_name, adapter)
        if not isinstance(val, str) or not val.strip():
            return ValidationResult(
                event=None,
                rejected=RejectedEvent(
                    raw_payload=raw_payload,
                    reason="missing_required_field",
                    field_name=field_name,
                    rejected_at=wall_time.astimezone(UTC),
                ),
            )
        if not _is_storable_text(val):
            return ValidationResult(
                event=None,
                rejected=RejectedEvent(
                    raw_payload=raw_payload,
                    reason="invalid_text",
                    field_name=field_name,
                    rejected_at=wall_time.astimezone(UTC),
                ),
            )
        text_values[field_name] = val.strip()

    for curr_field in REQUIRED_CURRENCY_FIELDS:
        val = _resolve_field(raw_payload, curr_field, adapter)
        if not isinstance(val, str) or not val.strip():
            return ValidationResult(
                event=None,
                rejected=RejectedEvent(
                    raw_payload=raw_payload,
                    reason="missing_currency",
                    field_name=curr_field,
                    rejected_at=wall_time.astimezone(UTC),
                ),
            )
        cleaned_curr = val.strip()
        if adapter.allowed_currencies and cleaned_curr not in adapter.allowed_currencies:
            return ValidationResult(
                event=None,
                rejected=RejectedEvent(
                    raw_payload=raw_payload,
                    reason="unknown_currency",
                    field_name=curr_field,
                    rejected_at=wall_time.astimezone(UTC),
                ),
            )
        text_values[curr_field] = cleaned_curr

    pay_format_val = _resolve_field(raw_payload, "pay_format", adapter)
    if not isinstance(pay_format_val, str) or not pay_format_val.strip():
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="missing_required_field",
                field_name="pay_format",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )
    pay_format = pay_format_val.strip()
    if adapter.allowed_formats and pay_format not in adapter.allowed_formats:
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="unknown_pay_format",
                field_name="pay_format",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    amt_paid = _parse_decimal(_resolve_field(raw_payload, "amount_paid", adapter))
    if amt_paid is None or not Decimal(0) < amt_paid < AMOUNT_LIMIT:
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="invalid_amount",
                field_name="amount_paid",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    amt_recv = _parse_decimal(_resolve_field(raw_payload, "amount_received", adapter))
    if amt_recv is None or not Decimal(0) < amt_recv < AMOUNT_LIMIT:
        return ValidationResult(
            event=None,
            rejected=RejectedEvent(
                raw_payload=raw_payload,
                reason="invalid_amount",
                field_name="amount_received",
                rejected_at=wall_time.astimezone(UTC),
            ),
        )

    amt_paid = _apply_unit_conversion(amt_paid, "amount_paid", event_time, adapter.unit_conversions)
    amt_recv = _apply_unit_conversion(
        amt_recv, "amount_received", event_time, adapter.unit_conversions
    )

    event = TransactionEvent(
        event_id=event_id,
        schema_version=raw_version,
        event_time=event_time,
        from_bank=text_values["from_bank"],
        from_account=text_values["from_account"],
        to_bank=text_values["to_bank"],
        to_account=text_values["to_account"],
        amount_paid=amt_paid,
        pay_currency=text_values["pay_currency"],
        amount_received=amt_recv,
        receiving_currency=text_values["receiving_currency"],
        pay_format=pay_format,
    )
    return ValidationResult(event=event, rejected=None)
