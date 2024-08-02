"""Classifier service entrypoint (live Kafka + Postgres evidence/incident loop when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from palamedes.decide import DecideConfig
from palamedes.evidence import RawWindowSignals
from palamedes.graph import classify_node_heartbeat
from services.classifier.handler import ClassifierProcessor
from services.classifier.settings import ClassifierSettings
from services.common import JsonLogger, ShutdownFlag, build_trace_headers, load_yaml_config
from services.common.bus import (
    create_kafka_consumer,
    create_kafka_producer,
    kafka_headers_from_mapping,
    open_postgres_connection,
)
from services.notifier.handler import build_alert


def persist_window_and_incident(
    conn: Any,
    evidence: Any,
    incident: Any | None,
    console_url: str,
) -> None:
    """Persist EvidenceRecord, IncidentRecord, and AlertQueue atomically in one transaction."""
    cur = conn.cursor()
    if incident is not None:
        cur.execute(
            """
            INSERT INTO ops.incidents (
              incident_id, opened_at, closed_at, trigger, verdict,
              stage, confidence, reasons, failing_steps
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            ON CONFLICT (incident_id) DO UPDATE SET
              closed_at = EXCLUDED.closed_at,
              verdict = EXCLUDED.verdict,
              stage = EXCLUDED.stage,
              confidence = EXCLUDED.confidence,
              reasons = EXCLUDED.reasons,
              failing_steps = EXCLUDED.failing_steps
            """,
            (
                str(incident.incident_id),
                incident.opened_at,
                incident.closed_at,
                incident.trigger,
                incident.verdict,
                incident.stage,
                incident.confidence,
                json.dumps(list(incident.reasons)),
                json.dumps(list(incident.failing_steps)),
            ),
        )
        inc_dict = {
            "incident_id": str(incident.incident_id),
            "verdict": incident.verdict,
            "stage": incident.stage,
            "reasons": list(incident.reasons),
        }
        action = "close" if incident.closed_at is not None else "create"
        payload = (
            {"alias": str(incident.incident_id)}
            if action == "close"
            else build_alert(inc_dict, console_url)
        )
        cur.execute(
            """
            INSERT INTO ops.alert_queue (incident_id, action, payload)
            VALUES (%s, %s, %s::jsonb)
            ON CONFLICT (incident_id, action) DO UPDATE SET
              payload = EXCLUDED.payload
            """,
            (str(incident.incident_id), action, json.dumps(payload)),
        )

    ev_dict = asdict(evidence)
    ev_dict["window_start"] = evidence.window_start.isoformat()
    ev_dict["window_end"] = evidence.window_end.isoformat()
    cur.execute(
        """
        INSERT INTO ops.evidence (window_start, window_end, incident_id, metrics)
        VALUES (%s, %s, %s, %s::jsonb)
        ON CONFLICT (window_start) DO UPDATE SET
          incident_id = EXCLUDED.incident_id,
          metrics = EXCLUDED.metrics
        """,
        (
            evidence.window_start,
            evidence.window_end,
            str(incident.incident_id) if incident is not None else None,
            json.dumps(ev_dict),
        ),
    )
    conn.commit()


def _query_dbt_and_releases(conn: Any) -> tuple[int | None, bool, int]:
    cur = conn.cursor()
    cur.execute(
        "SELECT failed_count FROM ops.dbt_runs ORDER BY executed_at DESC LIMIT 1"
    )
    row = cur.fetchone()
    dbt_failed = int(row[0]) if row else None
    dbt_ready = row is not None

    cur.execute(
        "SELECT count(*) FROM ops.releases WHERE released_at >= now() - interval '6 hours'"
    )
    rel_row = cur.fetchone()
    release_recent = 1 if (rel_row and int(rel_row[0]) > 0) else 0
    return dbt_failed, dbt_ready, release_recent


def query_elasticsearch_errors(
    es_url: str,
    window_start: datetime,
    window_end: datetime,
) -> tuple[int | None, str | None]:
    """Query Elasticsearch ERROR log count for a time window (returns None when unavailable)."""
    base = es_url.strip().rstrip("/")
    if not base:
        return None, "elasticsearch_not_configured"
    query = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"term": {"level": "ERROR"}},
                    {
                        "range": {
                            "ts": {
                                "gte": window_start.isoformat(),
                                "lte": window_end.isoformat(),
                            }
                        }
                    },
                ]
            }
        },
    }
    req = urllib.request.Request(
        f"{base}/palamedes-logs-*/_search",
        data=json.dumps(query).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
        total = doc.get("hits", {}).get("total", {})
        val = total.get("value") if isinstance(total, dict) else total
        return int(val), None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
        return None, "elasticsearch_down"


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
    proc = ClassifierProcessor(
        decide_config=cfg,
        calm_windows_to_close=int(raw_cfg.get("calm_windows_to_close", 2)),
    )
    logger.log("INFO", "classifier_started", "Cause classifier initialized")

    if os.environ.get("PALAMEDES_LIVE") == "1":
        conn = open_postgres_connection(settings.database_url)
        consumer = create_kafka_consumer(
            [
                settings.valid_topic,
                settings.dlq_topic,
                settings.scored_topic,
                settings.drift_topic,
            ],
            settings.kafka_bootstrap,
            group_id="palamedes-classifier",
        )
        producer = create_kafka_producer(settings.kafka_bootstrap)
        window_start = datetime.now(UTC)
        seen_total = valid_count = invalid_count = dup_count = alerts_count = 0
        acct_alerts: Counter[str] = Counter()
        score_jsd: float | None = None
        drift_alarm = False

        try:
            while not shutdown.stop_requested:
                for msg in consumer:
                    if shutdown.stop_requested:
                        break
                    payload: dict[str, Any] = msg.value if isinstance(msg.value, dict) else {}
                    if msg.topic == settings.valid_topic:
                        seen_total += 1
                        valid_count += 1
                    elif msg.topic == settings.dlq_topic:
                        seen_total += 1
                        if payload.get("reason") == "duplicate_event":
                            dup_count += 1
                        else:
                            invalid_count += 1
                    elif msg.topic == settings.scored_topic:
                        if bool(payload.get("is_alert")) and not bool(payload.get("is_shadow")):
                            alerts_count += 1
                            acct_alerts[str(payload.get("event_id", "unknown"))[:8]] += 1
                    elif msg.topic == settings.drift_topic:
                        val = payload.get("signal")
                        score_jsd = float(val) if val is not None else score_jsd
                        drift_alarm = bool(payload.get("alarm", False))

                    if seen_total >= settings.window_events or drift_alarm:
                        window_end = max(datetime.now(UTC), window_start + timedelta(seconds=1))
                        dbt_failed, dbt_ready, release_recent = _query_dbt_and_releases(conn)
                        statuses = {
                            "validator": classify_node_heartbeat(
                                "validator",
                                float(settings.window_events),
                                float(seen_total),
                                error_count=invalid_count,
                            ),
                            "scorer": classify_node_heartbeat(
                                "scorer",
                                float(max(valid_count, 1)),
                                float(valid_count),
                            ),
                        }
                        top10 = sum(c for _, c in acct_alerts.most_common(10))
                        err_count, err_reason = query_elasticsearch_errors(
                            settings.es_url, window_start, window_end
                        )
                        failures = {"error_ratio": err_reason} if err_reason else {}
                        signals = RawWindowSignals(
                            window_start=window_start,
                            window_end=window_end,
                            score_jsd=score_jsd,
                            alerts_count=alerts_count,
                            payments_count=valid_count,
                            normal_alert_rate=0.012,
                            normal_volume=float(settings.window_events),
                            mix_jsd=0.0,
                            top_10_accounts_alerts=top10,
                            invalid_count=invalid_count,
                            duplicate_count=dup_count,
                            total_raw_count=seen_total,
                            current_lag=1.0,
                            normal_lag=1.0,
                            error_count=err_count,
                            normal_error_count=1.0,
                            dbt_failed=dbt_failed,
                            release_recent=release_recent,
                            missing_signal=0,
                            alerts_removed=0.0 if release_recent else None,
                            source_failures=failures,
                        )
                        evidence, incident = proc.process_window(
                            signals=signals,
                            drift_alarm=drift_alarm,
                            normal_alert_count=max(1.0, settings.window_events * 0.012),
                            dbt_ready=dbt_ready,
                            node_statuses=statuses,
                        )
                        persist_window_and_incident(conn, evidence, incident, settings.console_url)
                        if incident is not None:
                            hdrs = kafka_headers_from_mapping(build_trace_headers())
                            producer.send(
                                settings.incidents_topic,
                                key=str(incident.incident_id),
                                value={
                                    "incident_id": str(incident.incident_id),
                                    "verdict": incident.verdict,
                                    "stage": incident.stage,
                                    "reasons": list(incident.reasons),
                                    "failing_steps": list(incident.failing_steps),
                                },
                                headers=hdrs,
                            )
                            producer.flush()
                        window_start = window_end
                        seen_total = valid_count = invalid_count = dup_count = alerts_count = 0
                        acct_alerts.clear()
                        drift_alarm = False
                    consumer.commit()
        finally:
            producer.close()
            consumer.close()
            conn.close()
            logger.log("INFO", "classifier_stopped", "Classifier shut down cleanly")


if __name__ == "__main__":
    run()
