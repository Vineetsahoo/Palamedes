"""Detector service entrypoint."""

from __future__ import annotations

from services.common import JsonLogger, ShutdownFlag, load_yaml_config
from services.detector.handler import DetectorProcessor
from services.detector.settings import DetectorSettings


def run() -> None:
    settings = DetectorSettings()
    logger = JsonLogger("detector", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    cfg = load_yaml_config(settings.detector_config_path)
    _proc = DetectorProcessor.create_or_restore(
        settings.state_path,
        n_t=int(cfg.get("target_events", 2500)),
        n_r=int(cfg.get("reference_events", 15000)),
        pct=float(cfg.get("percentile", 95)),
        history=int(cfg.get("history_size", 2000)),
        every=int(cfg.get("check_every", 200)),
        hold=int(cfg.get("hold_count", 5)),
        warmup=int(cfg.get("warmup_samples", 100)),
    )
    logger.log("INFO", "detector_started", "SAMM drift detector initialized")


if __name__ == "__main__":
    run()
