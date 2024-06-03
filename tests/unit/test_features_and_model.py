"""Unit tests for causal features, time split, XGBoost determinism, canary, and rollback."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from evaluation.train import generate_synthetic_training_corpus, train_and_save_model
from palamedes.features import CausalFeatureExtractor, time_split_indices
from palamedes.model import (
    CanaryConfig,
    account_bucket,
    route_model_for_account,
    score_stream,
    should_rollback_canary,
)
from palamedes.schema import TransactionEvent


def _make_tx(
    idx: int, sender: str = "1001", receiver: str = "2002", amt: str = "150.00"
) -> TransactionEvent:
    base = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    return TransactionEvent(
        event_id=uuid4(),
        schema_version=1,
        event_time=base + timedelta(minutes=idx),
        from_bank="001",
        from_account=sender,
        to_bank="002",
        to_account=receiver,
        amount_paid=Decimal(amt),
        pay_currency="US Dollar",
        amount_received=Decimal(amt),
        receiving_currency="US Dollar",
        pay_format="Wire",
    )


def test_time_split_is_strictly_chronological_and_disjoint() -> None:
    base = datetime(2022, 9, 6, 0, 0, tzinfo=UTC)
    times = [base + timedelta(minutes=i) for i in range(100)]
    tr, va, te = time_split_indices(times)
    assert len(tr) == 60 and len(va) == 20 and len(te) == 20
    assert max(times[i] for i in tr) < min(times[i] for i in va)
    assert max(times[i] for i in va) < min(times[i] for i in te)


def test_features_for_event_n_do_not_see_future_events() -> None:
    events = [
        _make_tx(i, sender="A1", receiver=f"B{i % 3}", amt=f"{100 + i}.00") for i in range(20)
    ]
    ext_short = CausalFeatureExtractor()
    vecs_short = [ext_short.extract_and_update(ev).values for ev in events[:10]]

    ext_full = CausalFeatureExtractor()
    vecs_full = [ext_full.extract_and_update(ev).values for ev in events]

    assert vecs_short[9] == vecs_full[9]
    assert vecs_short == vecs_full[:10]


def test_train_determinism_and_canary_routing(tmp_path: Path) -> None:
    m1, metrics1 = train_and_save_model(model_dir=tmp_path / "m1", seed=42)
    m2, metrics2 = train_and_save_model(model_dir=tmp_path / "m2", seed=42)
    assert metrics1 == metrics2

    events, _ = generate_synthetic_training_corpus(seed=7, n_normal=80, n_attack_batches=1)
    s1 = score_stream(events[:30], m1)
    s2 = score_stream(events[:30], m2)
    assert [x.score for x in s1] == [x.score for x in s2]

    # Canary routing: ~10% of 1000 accounts, deterministic per account
    cfg = CanaryConfig(active_version="v1", canary_version="v2", canary_pct=10)
    accts = [f"ACCT-{i}" for i in range(1000)]
    routed_first = [route_model_for_account(a, cfg) for a in accts]
    routed_second = [route_model_for_account(a, cfg) for a in accts]
    assert routed_first == routed_second
    share = sum(1 for v in routed_first if v == "v2") / len(accts)
    assert 0.08 <= share <= 0.12
    assert 0 <= account_bucket("ACCT-42") < 100

    # Auto-rollback
    rb, reason = should_rollback_canary(0.25, 1.1, 0.0, cfg)
    assert rb is True and reason == "canary_drift_exceeded"
