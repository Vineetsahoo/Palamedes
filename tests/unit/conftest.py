"""Small shared inputs for the unit tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from injector.core import make_normal_event
from palamedes.features import FEATURE_NAMES
from palamedes.model import FraudModel, train_xgboost_model


@pytest.fixture(scope="session")
def small_model() -> FraudModel:
    rng = np.random.default_rng(0)
    x = rng.random((200, len(FEATURE_NAMES)))
    y = (x[:, 0] > 0.8).astype(np.int64)
    return train_xgboost_model(
        x[:150], y[:150], x[150:], y[150:], model_version="test", num_boost_round=5
    )


@pytest.fixture
def raw_payments() -> list[dict[str, object]]:
    rng = np.random.default_rng(1)
    start = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    return [make_normal_event(rng, start + timedelta(seconds=i)) for i in range(20)]
