"""Strictly causal graph-window feature extraction for offline and live scoring."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from palamedes.schema import TransactionEvent

CURRENCY_INDEX: dict[str, int] = {
    "US Dollar": 1,
    "Euro": 2,
    "UK Pound": 3,
    "Swiss Franc": 4,
    "Yen": 5,
    "Yuan": 6,
    "Rupee": 7,
    "Real": 8,
    "Australian Dollar": 9,
    "Canadian Dollar": 10,
    "Bitcoin": 11,
    "Mexican Peso": 12,
    "Saudi Riyal": 13,
    "Ruble": 14,
    "Shekel": 15,
}

FORMAT_INDEX: dict[str, int] = {
    "Cheque": 1,
    "Wire": 2,
    "ACH": 3,
    "Credit Card": 4,
    "Cash": 5,
    "Bitcoin": 6,
    "Reinvestment": 7,
}

FEATURE_NAMES: tuple[str, ...] = (
    "log_amount_paid",
    "log_amount_received",
    "amount_ratio",
    "same_bank",
    "same_currency",
    "hour_sin",
    "hour_cos",
    "pay_currency_code",
    "recv_currency_code",
    "pay_format_code",
    "sender_out_count_1h",
    "sender_out_sum_1h",
    "sender_out_unique_1h",
    "sender_out_count_6h",
    "sender_out_sum_6h",
    "sender_in_count_6h",
    "sender_in_sum_6h",
    "receiver_in_count_1h",
    "receiver_in_sum_1h",
    "receiver_in_unique_1h",
    "receiver_in_count_6h",
    "receiver_in_sum_6h",
    "receiver_out_count_6h",
    "receiver_out_sum_6h",
    "fan_out_ratio_6h",
    "fan_in_ratio_6h",
    "short_cycle_2hop",
)


@dataclass(frozen=True)
class _EdgeRecord:
    event_time: datetime
    counterparty: str
    amount: float


@dataclass(frozen=True)
class FeatureVector:
    """Computed feature vector for one transaction event."""

    values: tuple[float, ...]

    def as_dict(self) -> dict[str, float]:
        """Return feature name to value mapping."""
        return dict(zip(FEATURE_NAMES, self.values, strict=True))


class CausalFeatureExtractor:
    """Maintains rolling per-account history and computes causal features on each event.

    Features for event N use ONLY events strictly before event N in arrival order,
    preventing any future data leakage between training/offline and live streaming.
    """

    def __init__(self, max_window_hours: int = 24, stale_freeze: bool = False) -> None:
        self._max_window = timedelta(hours=max_window_hours)
        self._stale_freeze = stale_freeze
        self._out_edges: dict[str, deque[_EdgeRecord]] = {}
        self._in_edges: dict[str, deque[_EdgeRecord]] = {}

    def set_stale_freeze(self, frozen: bool) -> None:
        """Toggle frozen state updates (used to simulate fault P6 stale features)."""
        self._stale_freeze = frozen

    def _evict_expired(
        self,
        queue: deque[_EdgeRecord],
        cutoff: datetime,
    ) -> None:
        while queue and queue[0].event_time < cutoff:
            queue.popleft()

    def _summarize(
        self,
        queue: deque[_EdgeRecord] | None,
        cutoff_1h: datetime,
        cutoff_6h: datetime,
    ) -> tuple[int, float, int, int, float, set[str]]:
        if not queue:
            return 0, 0.0, 0, 0, 0.0, set()
        c1 = 0
        s1 = 0.0
        u1: set[str] = set()
        c6 = 0
        s6 = 0.0
        u6: set[str] = set()
        for rec in queue:
            if rec.event_time >= cutoff_6h:
                c6 += 1
                s6 += rec.amount
                u6.add(rec.counterparty)
                if rec.event_time >= cutoff_1h:
                    c1 += 1
                    s1 += rec.amount
                    u1.add(rec.counterparty)
        return c1, s1, len(u1), c6, s6, u6

    def extract_and_update(self, event: TransactionEvent) -> FeatureVector:
        """Compute features using past events only, then record this event."""
        now_evt = event.event_time
        cutoff_max = now_evt - self._max_window
        cutoff_1h = now_evt - timedelta(hours=1)
        cutoff_6h = now_evt - timedelta(hours=6)

        sender = event.from_account
        receiver = event.to_account

        s_out_q = self._out_edges.get(sender)
        if s_out_q is not None:
            self._evict_expired(s_out_q, cutoff_max)
        s_in_q = self._in_edges.get(sender)
        if s_in_q is not None:
            self._evict_expired(s_in_q, cutoff_max)
        r_in_q = self._in_edges.get(receiver)
        if r_in_q is not None:
            self._evict_expired(r_in_q, cutoff_max)
        r_out_q = self._out_edges.get(receiver)
        if r_out_q is not None:
            self._evict_expired(r_out_q, cutoff_max)

        so_c1, so_s1, so_u1, so_c6, so_s6, so_partners6 = self._summarize(
            s_out_q, cutoff_1h, cutoff_6h
        )
        _, _, _, si_c6, si_s6, _ = self._summarize(s_in_q, cutoff_1h, cutoff_6h)
        ri_c1, ri_s1, ri_u1, ri_c6, ri_s6, ri_partners6 = self._summarize(
            r_in_q, cutoff_1h, cutoff_6h
        )
        _, _, _, ro_c6, ro_s6, ro_partners6 = self._summarize(r_out_q, cutoff_1h, cutoff_6h)

        # Short 2-hop cycle: receiver previously sent back to sender or shared bridge
        cycle_flag = 1.0 if (sender in ro_partners6 or bool(so_partners6 & ri_partners6)) else 0.0

        amt_paid = float(event.amount_paid)
        amt_recv = float(event.amount_received)
        amount_ratio = amt_recv / max(amt_paid, 0.01)

        hour_angle = 2.0 * math.pi * (now_evt.hour + now_evt.minute / 60.0) / 24.0
        fan_out_ratio = len(so_partners6) / max(so_c6, 1)
        fan_in_ratio = len(ri_partners6) / max(ri_c6, 1)

        values = (
            math.log1p(max(amt_paid, 0.0)),
            math.log1p(max(amt_recv, 0.0)),
            amount_ratio,
            1.0 if event.from_bank == event.to_bank else 0.0,
            1.0 if event.pay_currency == event.receiving_currency else 0.0,
            math.sin(hour_angle),
            math.cos(hour_angle),
            float(CURRENCY_INDEX.get(event.pay_currency, 0)),
            float(CURRENCY_INDEX.get(event.receiving_currency, 0)),
            float(FORMAT_INDEX.get(event.pay_format, 0)),
            float(so_c1),
            math.log1p(so_s1),
            float(so_u1),
            float(so_c6),
            math.log1p(so_s6),
            float(si_c6),
            math.log1p(si_s6),
            float(ri_c1),
            math.log1p(ri_s1),
            float(ri_u1),
            float(ri_c6),
            math.log1p(ri_s6),
            float(ro_c6),
            math.log1p(ro_s6),
            float(fan_out_ratio),
            float(fan_in_ratio),
            cycle_flag,
        )

        if not self._stale_freeze:
            self._out_edges.setdefault(sender, deque()).append(
                _EdgeRecord(event_time=now_evt, counterparty=receiver, amount=amt_paid)
            )
            self._in_edges.setdefault(receiver, deque()).append(
                _EdgeRecord(event_time=now_evt, counterparty=sender, amount=amt_recv)
            )

        return FeatureVector(values=values)


def time_split_indices(
    timestamps: Sequence[datetime],
    train_frac: float = 0.60,
    val_frac: float = 0.20,
) -> tuple[list[int], list[int], list[int]]:
    """Split sorted or unsorted timestamps chronologically without shuffling."""
    if not timestamps:
        return [], [], []
    if not (0.0 < train_frac < 1.0 and 0.0 < val_frac < 1.0 and train_frac + val_frac < 1.0):
        raise ValueError("Fractions must be positive and sum to less than 1.0")

    ordered = sorted(range(len(timestamps)), key=lambda idx: timestamps[idx])
    n = len(ordered)
    train_end = int(n * train_frac)
    val_end = int(n * (train_frac + val_frac))
    return ordered[:train_end], ordered[train_end:val_end], ordered[val_end:]
