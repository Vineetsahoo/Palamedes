"""Detector service entrypoint (supports live Kafka SAMM loop when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import os
from typing import Any

from services.common import JsonLogger, ShutdownFlag, load_yaml_config
from services.common.bus import run_kafka_worker
from services.detector.handler import DetectorProcessor
from services.detector.settings import DetectorSettings


def run() -> None:
    settings = DetectorSettings()
    logger = JsonLogger("detector", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    cfg = load_yaml_config(settings.detector_config_path)
    raw_mode = str(cfg.get("threshold_mode", "percentile"))
    mode = "spear" if raw_mode == "spear" else "percentile"
    proc = DetectorProcessor.create_or_restore(
        settings.state_path,
        n_t=int(cfg.get("target_events", 2500)),
        n_r=int(cfg.get("reference_events", 15000)),
        pct=float(cfg.get("percentile", 95)),
        history=int(cfg.get("history_size", 2000)),
        every=int(cfg.get("check_every", 200)),
        hold=int(cfg.get("hold_count", 5)),
        warmup=int(cfg.get("warmup_samples", 100)),
        threshold_mode=mode,
    )
    logger.log("INFO", "detector_started", "SAMM drift detector initialized", threshold_mode=mode)

    if os.environ.get("PALAMEDES_LIVE") == "1":

        def _handle(
            payload: dict[str, Any], _hdrs: dict[str, str]
        ) -> list[tuple[str, str, dict[str, Any]]]:
            reading = proc.process_score_event(payload)
            if reading is None:
                return []
            if reading.alarm:
                logger.log(
                    "WARN", "drift_alarm", "SAMM score drift alarm raised", jsd=reading.signal
                )
            return [
                (
                    "ops.drift",
                    str(payload.get("event_time", settings.run_id)),
                    {
                        "signal": round(reading.signal, 6),
                        "threshold": round(reading.threshold, 6)
                        if reading.threshold is not None
                        else None,
                        "alarm": reading.alarm,
                        "event_time": payload.get("event_time"),
                        "run_id": settings.run_id,
                    },
                )
            ]

        run_kafka_worker(
            service_name="detector",
            topics=[settings.scored_topic],
            group_id="palamedes-detector",
            handler_fn=_handle,
            bootstrap_servers=settings.kafka_bootstrap,
            logger=logger,
        )
        proc.save_state()  # keep scores seen since the last reading


if __name__ == "__main__":
    run()
