"""Load benchmark verifying core causal feature extraction + scoring throughput (N1)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from palamedes.features import CausalFeatureExtractor
from palamedes.schema import TransactionEvent


def test_feature_extraction_throughput_exceeds_target() -> None:
    base = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    events = [
        TransactionEvent(
            event_id=uuid4(),
            schema_version=1,
            event_time=base + timedelta(milliseconds=i * 10),
            from_bank="001",
            from_account=f"A{i % 200}",
            to_bank="002",
            to_account=f"B{(i * 7) % 200}",
            amount_paid=Decimal("125.50"),
            pay_currency="US Dollar",
            amount_received=Decimal("125.50"),
            receiving_currency="US Dollar",
            pay_format="Wire",
        )
        for i in range(5000)
    ]

    extractor = CausalFeatureExtractor()
    t0 = time.perf_counter()
    for ev in events:
        extractor.extract_and_update(ev)
    elapsed = time.perf_counter() - t0
    eps = len(events) / max(elapsed, 1e-6)
    assert eps > 1500.0, f"Feature extraction throughput too slow: {eps:.1f} eps"
