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
    canary_ver = cfg.get("canary_model_version")
    shadow_ver = cfg.get("shadow_model_version")
    canary_model = (
        load_model(settings.model_dir, str(canary_ver))
        if canary_ver and (settings.model_dir / f"{canary_ver}.meta.json").exists()
        else None
    )
    shadow_model = (
        load_model(settings.model_dir, str(shadow_ver))
        if shadow_ver and (settings.model_dir / f"{shadow_ver}.meta.json").exists()
        else None
    )
    canary_cfg = CanaryConfig(
        active_version=active_ver,
        canary_version=str(canary_ver) if canary_ver else None,
        shadow_version=str(shadow_ver) if shadow_ver else None,
        canary_pct=int(cfg.get("canary_pct", 0)),
        max_drift_jsd=float(cfg.get("canary_max_drift_jsd", 0.15)),
        max_alert_rate_ratio=float(cfg.get("canary_max_alert_rate_ratio", 2.5)),
        max_error_rate=float(cfg.get("canary_max_error_rate", 0.02)),
    )
    processor = ScorerProcessor(
        active_model=active_model,
        canary_config=canary_cfg,
        canary_model=canary_model,
        shadow_model=shadow_model,
        alert_limit_override=float(cfg["alert_limit"]) if cfg.get("alert_limit") else None,
    )
    logger.log(
        "INFO",
        "scorer_started",
        "Scorer initialized",
        model_version=active_ver,
        canary_version=canary_cfg.canary_version,
        shadow_version=canary_cfg.shadow_version,
    )

    if os.environ.get("PALAMEDES_LIVE") == "1":
        seen = {"active": 0, "active_alerts": 0, "canary": 0, "canary_alerts": 0}

        def _handle(
            payload: dict[str, Any], _hdrs: dict[str, str]
        ) -> list[tuple[str, str, dict[str, Any]]]:
            emitted = processor.process_raw_valid(payload)
            out: list[tuple[str, str, dict[str, Any]]] = [
                (settings.scored_topic, str(item["event_id"]), dict(item)) for item in emitted
            ]
            for item in emitted:
                if bool(item.get("is_shadow")):
                    continue
                if item.get("model_version") == canary_cfg.canary_version:
                    seen["canary"] += 1
                    seen["canary_alerts"] += int(bool(item.get("is_alert")))
                else:
                    seen["active"] += 1
                    seen["active_alerts"] += int(bool(item.get("is_alert")))
            if (
                canary_model is not None
                and not processor.canary_rolled_back
                and seen["canary"] >= 50
            ):
                active_rate = max(seen["active_alerts"] / max(seen["active"], 1), 0.005)
                canary_rate = seen["canary_alerts"] / max(seen["canary"], 1)
                ratio = canary_rate / active_rate
                rolled_back, reason = processor.check_canary_health(
                    drift_jsd=None, alert_rate_ratio=ratio, error_rate=0.0
                )
                if rolled_back:
                    logger.log(
                        "WARN",
                        "canary_auto_rollback",
                        "Reverted canary model to active version",
                        reason=reason,
                        ratio=round(ratio, 3),
                    )
                    out.append(
                        (
                            "ops.releases",
                            active_ver,
                            {
                                "part": "model",
                                "old_version": canary_cfg.canary_version,
                                "new_version": active_ver,
                                "outcome": "rolled_back",
                                "reason": reason,
                            },
                        )
                    )
            return out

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
