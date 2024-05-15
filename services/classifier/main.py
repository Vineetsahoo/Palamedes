"""Classifier service entrypoint."""

from __future__ import annotations

from palamedes.decide import DecideConfig
from services.classifier.handler import ClassifierProcessor
from services.classifier.settings import ClassifierSettings
from services.common import JsonLogger, ShutdownFlag, load_yaml_config


def run() -> None:
    settings = ClassifierSettings()
    logger = JsonLogger("classifier", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()

    raw_cfg = load_yaml_config(settings.decide_config_path)
    cfg = DecideConfig(
        fault_limits=dict(raw_cfg.get("fault_limits", {})),
        alerts_removed_threshold=float(raw_cfg.get("alerts_removed_threshold", 0.80)),
        top_account_share_threshold=float(raw_cfg.get("top_account_share_threshold", 0.30)),
        alert_rate_ratio_threshold=float(raw_cfg.get("alert_rate_ratio_threshold", 2.0)),
        volume_ratio_threshold=float(raw_cfg.get("volume_ratio_threshold", 1.5)),
        volume_alert_rate_max_threshold=float(raw_cfg.get("volume_alert_rate_max_threshold", 1.5)),
    )
    _proc = ClassifierProcessor(
        decide_config=cfg,
        calm_windows_to_close=int(raw_cfg.get("calm_windows_to_close", 2)),
    )
    logger.log("INFO", "classifier_started", "Cause classifier initialized")


if __name__ == "__main__":
    run()
