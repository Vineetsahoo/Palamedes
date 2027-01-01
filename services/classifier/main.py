"""Classifier service entrypoint (live Kafka + Postgres evidence/incident loop when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from palamedes.concentration import MIN_ALERTS, AlertAccounts, linked_alerts, second_look
from palamedes.decide import DecideConfig
from palamedes.evidence import (
    NORMAL_ALERT_RATE,
    RawWindowSignals,
    count_alerts_touching_top_accounts,
    release_growth,
    share_removed,
)
from palamedes.graph import NodeStatus, classify_node_heartbeat
from palamedes.schema import IncidentRecord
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

CALM_ALERTS = 2000  # how many earlier alerts show what is ordinary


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
              closed_at = COALESCE(EXCLUDED.closed_at, ops.incidents.closed_at),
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
              payload = EXCLUDED.payload,
              -- send again only when the alert really changed (same alias, so still one alert)
              sent_at = CASE
                WHEN ops.alert_queue.payload IS DISTINCT FROM EXCLUDED.payload THEN NULL
                ELSE ops.alert_queue.sent_at
              END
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


def _query_dbt_and_releases(
    conn: Any, since: datetime, lookback_hours: int
) -> tuple[int | None, bool, int]:
    """Return (failed dbt tests, whether dbt ran after `since`, whether a release is recent)."""
    cur = conn.cursor()
    cur.execute(
        "SELECT failed_count, executed_at FROM ops.dbt_runs ORDER BY executed_at DESC LIMIT 1"
    )
    row = cur.fetchone()
    dbt_failed = int(row[0]) if row else None
    dbt_ready = bool(row) and row[1] >= since

    cur.execute(
        "SELECT count(*) FROM ops.releases WHERE outcome = 'live' AND released_at >= now() - make_interval(hours => %s)",
        (lookback_hours,),
    )
    rel_row = cur.fetchone()
    release_recent = 1 if (rel_row and int(rel_row[0]) > 0) else 0
    return dbt_failed, dbt_ready, release_recent


def load_open_incident(conn: Any) -> IncidentRecord | None:
    """Restore the open incident after a restart so it is continued, not opened twice (F9)."""
    cur = conn.cursor()
    cur.execute(
        """
        SELECT incident_id::text, opened_at, trigger, verdict, stage,
               confidence, reasons, failing_steps, feedback
        FROM ops.incidents WHERE closed_at IS NULL ORDER BY opened_at DESC LIMIT 1
        """
    )
    row = cur.fetchone()
    conn.commit()
    if row is None:
        return None
    return IncidentRecord(
        incident_id=UUID(row[0]),
        opened_at=row[1],
        closed_at=None,
        trigger=row[2],
        verdict=row[3],
        stage=row[4],
        confidence=row[5],
        reasons=tuple(row[6]),
        failing_steps=tuple(row[7]),
        feedback=row[8],
    )


def load_calm_alerts(conn: Any) -> list[AlertAccounts]:
    """Alerts from windows without an incident, oldest first, so a restart forgets nothing."""
    cur = conn.cursor()
    cur.execute(
        """
        SELECT t.from_account, t.to_account
        FROM ops.scores s
        JOIN raw.transactions t ON t.event_id = s.event_id
        JOIN ops.evidence e ON s.scored_at >= e.window_start AND s.scored_at < e.window_end
        WHERE e.incident_id IS NULL AND NOT s.is_shadow AND s.revision = 1
          AND s.is_alert AND coalesce(s.older_is_alert, true)
        ORDER BY s.scored_at DESC LIMIT %s
        """,
        (CALM_ALERTS,),
    )
    rows = [(str(sender), str(receiver)) for sender, receiver in cur.fetchall()]
    conn.commit()
    return rows[::-1]


def _analyst_closed_at(conn: Any, open_incident: IncidentRecord | None) -> datetime | None:
    """Return when an analyst closed the tracked incident in the console, if they did."""
    if open_incident is None:
        return None
    cur = conn.cursor()
    cur.execute(
        "SELECT closed_at FROM ops.incidents WHERE incident_id = %s::uuid",
        (str(open_incident.incident_id),),
    )
    row = cur.fetchone()
    return row[0] if row else None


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
    except urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError:
        return None, "elasticsearch_down"


@dataclass
class LiveWindow:
    """Counts one evidence window; anything not measured here stays None, never 0."""

    started_at: datetime
    score_jsd: float | None = None
    drift_alarm: bool = False
    valid_count: int = 0
    invalid_count: int = 0
    dup_count: int = 0
    scored_count: int = 0
    scorer_was_quiet: bool = False  # the window before this one held no scores
    alert_accounts: list[AlertAccounts] = field(default_factory=list)
    # Payments that two versions judged, after a release
    judged_twice: int = 0
    judged_alerts: int = 0
    older_alerts: int = 0
    kept: list[AlertAccounts] = field(default_factory=list)  # both versions raise these
    release: dict[str, Any] | None = None

    @property
    def seen_total(self) -> int:
        return self.valid_count + self.invalid_count + self.dup_count

    def add(self, topic: str, payload: Mapping[str, Any], settings: ClassifierSettings) -> None:
        if topic == settings.valid_topic:
            self.valid_count += 1
        elif topic == settings.dlq_topic:
            if payload.get("reason") == "duplicate_event":
                self.dup_count += 1
            else:
                self.invalid_count += 1
        elif topic == settings.scored_topic:
            if payload.get("is_shadow"):
                return
            self.scored_count += 1
            accounts = (str(payload.get("from_account")), str(payload.get("to_account")))
            is_alert, older = bool(payload.get("is_alert")), payload.get("older_is_alert")
            if is_alert:
                self.alert_accounts.append(accounts)
            if older is not None:
                self.judged_twice += 1
                self.judged_alerts += is_alert
                self.older_alerts += bool(older)
                if is_alert and older:
                    self.kept.append(accounts)
                self.release = {
                    "release_id": payload.get("release_id"),
                    "bad": {
                        "model": payload.get("model_version"),
                        "alert_limit": payload.get("alert_limit"),
                    },
                    "good": {
                        "model": payload.get("older_version"),
                        "alert_limit": payload.get("older_alert_limit"),
                    },
                }
        elif topic == settings.drift_topic:
            if payload.get("signal") is not None:
                self.score_jsd = float(payload["signal"])
            self.drift_alarm = bool(payload.get("alarm", False))

    def node_statuses(self, settings: ClassifierSettings) -> dict[str, NodeStatus]:
        # Kafka may hand over one topic before the other, so one window without scores says
        # nothing. Two in a row mean that the scorer stopped.
        scorer_stopped = self.scored_count == 0 and self.scorer_was_quiet
        return {
            "validator": classify_node_heartbeat(
                "validator",
                float(settings.window_events),
                float(self.seen_total),
                error_count=self.invalid_count,
            ),
            "scorer": classify_node_heartbeat(
                "scorer",
                float(max(self.valid_count, 1)),
                0.0 if scorer_stopped else float(max(self.valid_count, 1)),
            ),
        }

    def signals(
        self,
        settings: ClassifierSettings,
        window_end: datetime,
        dbt_failed: int | None,
        release_recent: int,
        calm_alerts: Sequence[AlertAccounts] = (),
    ) -> RawWindowSignals:
        compare = bool(release_recent) and self.judged_twice > 0
        normal = self.judged_twice * NORMAL_ALERT_RATE
        err_count, err_reason = query_elasticsearch_errors(
            settings.es_url, self.started_at, window_end
        )
        return RawWindowSignals(
            window_start=self.started_at,
            window_end=window_end,
            score_jsd=self.score_jsd,
            alerts_count=len(self.alert_accounts),
            payments_count=self.valid_count,
            scored_count=self.scored_count,
            normal_alert_rate=NORMAL_ALERT_RATE,
            normal_volume=float(settings.window_events),
            mix_jsd=None,
            top_10_accounts_alerts=count_alerts_touching_top_accounts(self.alert_accounts),
            invalid_count=self.invalid_count,
            duplicate_count=self.dup_count,
            total_raw_count=self.seen_total,
            current_lag=None,
            normal_lag=None,
            error_count=err_count,
            normal_error_count=1.0,
            dbt_failed=dbt_failed,
            release_recent=release_recent,
            missing_signal=None,
            # One alert more or less is chance, so a release needs several of its own to be blamed.
            alerts_removed=(
                share_removed(self.judged_alerts, self.older_alerts, normal)
                if self.judged_alerts - len(self.kept) >= MIN_ALERTS
                else 0.0
            )
            if compare
            else None,
            release_growth=release_growth(self.judged_alerts, self.older_alerts, len(self.kept))
            if compare
            else None,
            second_look=second_look(self.kept, calm_alerts) if compare else None,
            linked_count=linked_alerts(self.alert_accounts),
            first_look=second_look(self.alert_accounts, calm_alerts),
            source_failures={"error_ratio": err_reason} if err_reason else {},
        )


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
        release_growth_threshold=float(raw_cfg.get("release_growth_threshold", 2.0)),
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
        proc.tracker.open_incident = load_open_incident(conn)
        calm_alerts: deque[AlertAccounts] = deque(load_calm_alerts(conn), maxlen=CALM_ALERTS)
        window = LiveWindow(started_at=datetime.now(UTC))

        try:
            while not shutdown.stop_requested:
                for msg in consumer:
                    if shutdown.stop_requested:
                        break
                    window.add(
                        msg.topic, msg.value if isinstance(msg.value, dict) else {}, settings
                    )
                    if window.seen_total < settings.window_events and not window.drift_alarm:
                        continue

                    window_end = max(datetime.now(UTC), window.started_at + timedelta(seconds=1))
                    open_incident = proc.tracker.open_incident
                    since = open_incident.opened_at if open_incident else window.started_at
                    dbt_failed, dbt_ready, release_recent = _query_dbt_and_releases(
                        conn, since, int(raw_cfg.get("release_lookback_hours", 2))
                    )
                    evidence, incident = proc.process_window(
                        signals=window.signals(
                            settings, window_end, dbt_failed, release_recent, tuple(calm_alerts)
                        ),
                        drift_alarm=window.drift_alarm,
                        normal_alert_count=max(
                            1.0,
                            max(settings.window_events, window.scored_count) * NORMAL_ALERT_RATE,
                        ),
                        dbt_ready=dbt_ready,
                        node_statuses=window.node_statuses(settings),
                        analyst_closed_at=_analyst_closed_at(conn, open_incident),
                    )
                    persist_window_and_incident(conn, evidence, incident, settings.console_url)
                    if incident is None:
                        calm_alerts.extend(
                            window.kept if window.judged_twice else window.alert_accounts
                        )
                    else:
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
                                "release": window.release,
                            },
                            headers=hdrs,
                        )
                        producer.flush()
                    window = LiveWindow(
                        started_at=window_end,
                        score_jsd=window.score_jsd,
                        scorer_was_quiet=window.scored_count == 0,
                    )
                    # Counts live in memory, so a partial window must be read again after a crash.
                    consumer.commit()
        finally:
            producer.close()
            consumer.close()
            conn.close()
            logger.log("INFO", "classifier_stopped", "Classifier shut down cleanly")


if __name__ == "__main__":
    run()
