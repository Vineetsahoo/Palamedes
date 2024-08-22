"""Load benchmark verifying core causal feature extraction + scoring throughput (N1)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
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


def test_validator_and_scorer_end_to_end_latency_n1_n2(tmp_path: Path) -> None:
    """Verify full Validator -> CausalFeatureExtractor -> FraudModel scoring meets N1 (>=1500 eps) & N2 (p95 <= 2s)."""
    from pathlib import Path as _Path

    from evaluation.train import train_and_save_model
    from palamedes.model import CanaryConfig, load_model
    from palamedes.schema import AdapterConfig
    from services.scorer.handler import ScorerProcessor
    from services.validator.handler import ValidatorProcessor

    model_dir = _Path("models")
    if (model_dir / "xgb-hi-small-v1.0.meta.json").exists():
        model = load_model(model_dir, "xgb-hi-small-v1.0")
    else:
        model, _ = train_and_save_model(model_dir=tmp_path / "models", seed=42)

    validator = ValidatorProcessor(AdapterConfig(accepted_schema_versions=(1,)))
    scorer = ScorerProcessor(model, CanaryConfig(active_version=model.metadata.model_version))

    base = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    raw_batch = [
        {
            "event_id": str(uuid4()),
            "schema_version": 1,
            "event_time": (base + timedelta(milliseconds=i * 10)).isoformat(),
            "from_bank": "001",
            "from_account": f"A{i % 200}",
            "to_bank": "002",
            "to_account": f"B{(i * 7) % 200}",
            "amount_paid": "125.50",
            "pay_currency": "US Dollar",
            "amount_received": "125.50",
            "receiving_currency": "US Dollar",
            "pay_format": "Wire",
        }
        for i in range(2500)
    ]

    latencies: list[float] = []
    t_start = time.perf_counter()
    scored_count = 0
    for raw in raw_batch:
        ev_t0 = time.perf_counter()
        topic, payload = validator.process_one(raw)
        if topic == "tx.valid":
            out = scorer.process_raw_valid(payload)
            scored_count += len(out)
        latencies.append(time.perf_counter() - ev_t0)
    total_elapsed = time.perf_counter() - t_start

    assert scored_count == len(raw_batch)
    eps = len(raw_batch) / max(total_elapsed, 1e-6)
    p95 = sorted(latencies)[int(0.95 * len(latencies))]
    assert eps >= 1500.0, f"End-to-end validator+scorer throughput below N1 (1500 eps): {eps:.1f}"
    assert p95 <= 2.0, f"p95 latency exceeded N2 (2.0s): {p95:.4f}s"
