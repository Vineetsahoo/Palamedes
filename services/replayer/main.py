"""Replayer service entrypoint."""

from __future__ import annotations

import json

import pandas as pd

from services.common import JsonLogger, ShutdownFlag
from services.replayer.handler import replay_in_order, row_to_raw_event
from services.replayer.settings import ReplayerSettings


def run() -> None:
    settings = ReplayerSettings()
    logger = JsonLogger("replayer", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()

    if not settings.input_path.exists():
        logger.log(
            "ERROR", "input_missing", "Replay dataset file not found", path=str(settings.input_path)
        )
        return

    df = pd.read_parquet(settings.input_path)
    events = (row_to_raw_event(rec) for rec in df.to_dict(orient="records"))
    emitted = replay_in_order(
        events,
        speed=settings.speed,
        emit=lambda payload: (
            logger.log(
                "DEBUG", "tx_raw_emitted", "Emitted event", count=1, event_id=payload["event_id"]
            )
            if False
            else None
        ),
    )
    logger.log(
        "INFO",
        "replay_complete",
        "Finished replaying transactions",
        count=emitted,
        speed=settings.speed,
    )
    _ = json.dumps({"emitted": emitted})


if __name__ == "__main__":
    run()
