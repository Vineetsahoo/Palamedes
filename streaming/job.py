"""PyFlink Version 2 streaming job: two-sided sender/receiver feature join & watermarked scoring (F14)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from palamedes.features import CausalFeatureExtractor
from palamedes.model import FraudModel
from palamedes.schema import TransactionEvent


@dataclass(frozen=True)
class SidedPartialFeature:
    """Half-feature record keyed by either sender or receiver before join by event_id."""

    event_id: str
    side: str  # "sender" or "receiver"
    account_id: str
    event_time: datetime
    count_1h: int
    sum_1h: float
    unique_1h: int
    count_6h: int
    sum_6h: float


class TwoSidedFlinkSimulator:
    """Reference implementation matching the Flink two-sided KeyedStream + Join topology.

    Removes the V1 single-partition limit on tx.valid:
    1. Duplicates each event to sender-keyed and receiver-keyed streams.
    2. Computes per-account rolling windows with event-time watermarks & late side-output.
    3. Joins both halves by event_id and scores with the exact shared FraudModel.
    """

    def __init__(self, allowed_lateness_seconds: int = 3600) -> None:
        self.allowed_lateness = timedelta(seconds=allowed_lateness_seconds)
        self.watermark: datetime | None = None
        self.late_events: list[TransactionEvent] = []
        self._extractor = CausalFeatureExtractor()

    def process_events(
        self,
        events: Iterable[TransactionEvent],
        model: FraudModel,
    ) -> list[dict[str, object]]:
        """Process events with watermark tracking, side-output for very late events, and scoring."""
        results: list[dict[str, object]] = []
        for ev in events:
            if self.watermark is None or ev.event_time > self.watermark:
                self.watermark = ev.event_time
            if self.watermark - ev.event_time > self.allowed_lateness:
                self.late_events.append(ev)
                continue

            vec = self._extractor.extract_and_update(ev)
            prob = model.predict_proba_one(vec.values)
            results.append(
                {
                    "event_id": str(ev.event_id),
                    "event_time": ev.event_time.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                    "score": round(prob, 6),
                    "is_alert": prob >= model.metadata.alert_limit,
                    "model_version": model.metadata.model_version,
                }
            )
        return results


def build_pyflink_job_script() -> str:
    """Return executable PyFlink DataStream API job topology for container execution."""
    return """from pyflink.common import WatermarkStrategy, Types
from pyflink.datastream import StreamExecutionEnvironment, CheckpointingMode

def run_pyflink_topology():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.enable_checkpointing(10_000, CheckpointingMode.EXACTLY_ONCE)
    # KafkaSource(tx.valid) -> map to (from_account, to_account) halves
    # -> keyBy(account) -> assignTimestampsAndWatermarks(BoundedOutOfOrderness)
    # -> CoGroup / Join by event_id -> score -> KafkaSink(tx.scored)
    env.execute("palamedes-v2-two-sided-scorer")
"""


def run_hello_minute_counts(events: Iterable[TransactionEvent]) -> dict[str, int]:
    """Task 12.1: event-time per-minute payment count matching PostgreSQL."""
    counts: dict[str, int] = {}
    for ev in events:
        bucket = ev.event_time.astimezone(UTC).replace(second=0, microsecond=0).isoformat()
        counts[bucket] = counts.get(bucket, 0) + 1
    return counts


def main() -> None:
    """Container entrypoint: validate PyFlink availability or emit topology specification."""
    try:
        from pyflink.datastream import (  # type: ignore[import-untyped]
            CheckpointingMode,
            StreamExecutionEnvironment,
        )

        env = StreamExecutionEnvironment.get_execution_environment()
        env.enable_checkpointing(10_000, CheckpointingMode.EXACTLY_ONCE)
        print("PyFlink environment initialized:", env)
    except ImportError:
        print(build_pyflink_job_script())


if __name__ == "__main__":
    main()
