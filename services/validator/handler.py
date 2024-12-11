"""Validator handler: schema check, duplicate counting, and tx.valid / tx.dlq routing."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from palamedes.schema import (
    AdapterConfig,
    RejectedEvent,
    TransactionEvent,
    validate_and_adapt_event,
)

MAX_REMEMBERED = 200_000


def _remember(seen: OrderedDict[Any, None], key: UUID | str, limit: int) -> None:
    """Add a key and drop the oldest one above the limit."""
    seen[key] = None
    if len(seen) > limit:
        seen.popitem(last=False)  # a plain dict would scan all deleted slots here


class ValidatorProcessor:
    """Stateful validator tracking invalid and duplicate rates before dropping repeats."""

    def __init__(self, adapter: AdapterConfig, max_remembered: int = MAX_REMEMBERED) -> None:
        self.adapter = adapter
        self.max_remembered = max_remembered
        self._seen_ids: OrderedDict[UUID, None] = OrderedDict()
        self._seen_contents: OrderedDict[str, None] = OrderedDict()
        self.total_seen = 0
        self.invalid_count = 0
        self.duplicate_count = 0

    def process_one(
        self,
        raw_payload: Mapping[str, object],
        wall_time: datetime | None = None,
    ) -> tuple[str, dict[str, object]]:
        """Validate one tx.raw message and return (topic, payload)."""
        now_wall = wall_time or datetime.now(UTC)
        self.total_seen += 1
        result = validate_and_adapt_event(raw_payload, self.adapter, now_wall)

        if result.rejected is not None:
            self.invalid_count += 1
            return "tx.dlq", self._serialize_rejected(result.rejected)

        assert result.event is not None
        event = result.event
        is_dup = event.event_id in self._seen_ids
        if not is_dup and self.adapter.content_dedup_enabled:
            fp = event.content_fingerprint()
            if fp in self._seen_contents:
                is_dup = True
            else:
                _remember(self._seen_contents, fp, self.max_remembered)

        if is_dup:
            self.duplicate_count += 1
            return "tx.dlq", {
                "raw_payload": dict(raw_payload),
                "reason": "duplicate_event",
                "field_name": "event_id",
                "rejected_at": now_wall.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            }

        _remember(self._seen_ids, event.event_id, self.max_remembered)
        return "tx.valid", self._serialize_valid(event)

    @staticmethod
    def _serialize_valid(event: TransactionEvent) -> dict[str, object]:
        return {
            "event_id": str(event.event_id),
            "schema_version": event.schema_version,
            "event_time": event.event_time.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "from_bank": event.from_bank,
            "from_account": event.from_account,
            "to_bank": event.to_bank,
            "to_account": event.to_account,
            "amount_paid": str(event.amount_paid),
            "pay_currency": event.pay_currency,
            "amount_received": str(event.amount_received),
            "receiving_currency": event.receiving_currency,
            "pay_format": event.pay_format,
        }

    @staticmethod
    def _serialize_rejected(rej: RejectedEvent) -> dict[str, object]:
        data = asdict(rej)
        data["raw_payload"] = dict(rej.raw_payload)
        data["rejected_at"] = rej.rejected_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
        return data
