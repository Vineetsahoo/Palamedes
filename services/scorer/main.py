"""Scorer service entrypoint (supports live Kafka worker mode when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import os
from typing import Any

from palamedes.model import CanaryConfig, load_model
from services.common import JsonLogger, ShutdownFlag, load_yaml_config
from services.common.bus import run_kafka_worker
from services.scorer.handler import ScorerProcessor
from services.scorer.settings import ScorerSettings


def run() -> None:
    settings = ScorerSettings()
    logger = JsonLogger("scorer", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()

    cfg = load_yaml_config(settings.scoring_config_path)
    active_ver = str(cfg.get("active_model_version", "xgb-hi-small-v1.0"))
    if not (settings.model_dir / f"{active_ver}.meta.json").exists():
        logger.log(
            "WARN", "model_missing", "Active model artifact not found yet", model_version=active_ver
        )
        return

    active_model = load_model(settings.model_dir, active_ver)
    canary_cfg = CanaryConfig(
        active_version=active_ver,
        canary_version=cfg.get("canary_model_version"),
        shadow_version=cfg.get("shadow_model_version"),
        canary_pct=int(cfg.get("canary_pct", 0)),
        max_drift_jsd=float(cfg.get("canary_max_drift_jsd", 0.15)),
        max_alert_rate_ratio=float(cfg.get("canary_max_alert_rate_ratio", 2.5)),
        max_error_rate=float(cfg.get("canary_max_error_rate", 0.02)),
    )
    processor = ScorerProcessor(
        active_model=active_model,
        canary_config=canary_cfg,
        alert_limit_override=float(cfg["alert_limit"]) if cfg.get("alert_limit") else None,
    )
    logger.log("INFO", "scorer_started", "Scorer initialized", model_version=active_ver)

    if os.environ.get("PALAMEDES_LIVE") == "1":

        def _handle(
            payload: dict[str, Any], _hdrs: dict[str, str]
        ) -> list[tuple[str, str, dict[str, Any]]]:
            emitted = processor.process_raw_valid(payload)
            return [(settings.scored_topic, str(item["event_id"]), dict(item)) for item in emitted]

        run_kafka_worker(
            service_name="scorer",
            topics=[settings.valid_topic],
            group_id="palamedes-scorer",
            handler_fn=_handle,
            bootstrap_servers=settings.kafka_bootstrap,
            logger=logger,
        )


if __name__ == "__main__":
    run()
