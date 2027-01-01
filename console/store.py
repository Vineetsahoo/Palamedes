"""Console data store: connects to PostgreSQL when available or provides deterministic sample/live state."""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4

import psycopg

from console.live_repair import LiveRepair, seal_line
from console.live_repair import load as load_live_repairs
from evaluation.gate import run_replay_gate
from evaluation.pack import ReplayPack, save_replay_pack
from injector.core import calm_alert_pairs
from injector.mixed import inject_incident
from palamedes.concentration import second_look
from palamedes.decide import decide
from palamedes.evidence import (
    RawWindowSignals,
    build_evidence_record,
    count_alerts_touching_top_accounts,
)
from palamedes.graph import (
    build_default_platform_graph,
    classify_node_heartbeat,
    rank_failing_steps,
)
from palamedes.schema import AdapterConfig, EvidenceRecord, IncidentRecord, validate_and_adapt_event
from palamedes.summary import summarize_incident_plain_language
from services.common import JsonLogger
from services.notifier.handler import ROUTES

_CONSOLE_LOG = JsonLogger("console")
SYNC_SECONDS = 2.0
MAX_SIMULATIONS = 100
KIBANA_URL = "http://127.0.0.1:5601"
# Sample repairs have no pull request of their own, so they link to this project's list.
PULLS_URL = (
    f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', 'Vineetsahoo/Palamedes')}/pulls"
)


def _kibana_link(run_id: str, start: datetime, end: datetime) -> str:
    """Open Discover with its time range (_g) and its run_id query (_a) filled in."""
    first, last = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (start, end))
    query = quote(f'run_id:"{run_id}"', safe="")
    return (
        f"{KIBANA_URL}/app/discover#/?_g=(time:(from:'{first}',to:'{last}'))"
        f"&_a=(query:(language:kuery,query:'{query}'))"
    )


def _is_stored_incident(incident_id: str) -> bool:
    """Sample and simulated incidents have readable ids and no database row."""
    try:
        UUID(incident_id)
    except ValueError:
        return False
    return True


@dataclass
class ConsoleEvidenceRow:
    """One row in the shared-time-axis evidence table on the incident detail page."""

    key: str
    label: str
    source: str
    now_display: str
    normal_display: str
    points_to_attack: bool
    is_missing: bool
    missing_reason: str
    first_mover: bool
    changed_at: str
    series: list[float]


@dataclass
class ConsoleIncidentView:
    """Complete view model for one incident and its repair/alert state."""

    incident_id: str
    opened_at: str
    closed_at: str | None
    trigger: str
    verdict: str
    verdict_display: str
    verdict_object: str
    verdict_ground: str
    possible_attack: bool
    possible_attack_note: str
    stage: str
    stage_line: str
    priority: str
    team: str
    reasons: list[str]
    failing_steps: list[str]
    feedback: str | None
    run_id: str
    kibana_url: str
    alert_status_text: str
    accepted_by: str | None
    alert_sent: bool
    alert_closed: bool
    summary_text: str
    evidence_rows: list[ConsoleEvidenceRow]
    repair: dict[str, Any] | None = None
    releases_nearby: list[dict[str, str]] = field(default_factory=list)
    live_repair: LiveRepair | None = None
    seal_line: str = ""


def _verdict_presentation(verdict: str) -> tuple[str, str, str, bool]:
    possible_attack = verdict.endswith("_and_possible_attack")
    base = verdict.replace("_and_possible_attack", "")
    mapping = {
        "attack": ("ATTACK", "king.webp", "red"),
        "sales_rush": ("SALES RUSH", "box1.webp", "bone"),
        "pipeline_fault": ("PIPELINE FAULT", "tv.webp", "ink"),
        "bad_release": ("BAD RELEASE", "dominoes.webp", "bone"),
        "undetermined": ("UNDETERMINED", "die.webp", "rule"),
    }
    title, obj, ground = mapping.get(base, ("UNDETERMINED", "die.webp", "rule"))
    return title, obj, ground, possible_attack


def _spark_series(base: float, spike: float, step_at: int, seed: int = 1) -> list[float]:
    pts: list[float] = []
    for i in range(60):
        wobble = ((i * 17 + seed * 13) % 7 - 3) * 0.015
        val = base + wobble if i < step_at else spike + wobble
        pts.append(max(0.02, min(0.98, val)))
    return pts


def _build_evidence_rows(
    ev: EvidenceRecord, verdict: str, has_timeline: bool = True
) -> list[ConsoleEvidenceRow]:
    possible_attack = "attack" in verdict
    rows: list[ConsoleEvidenceRow] = [
        ConsoleEvidenceRow(
            key="invalid_rate",
            label="Invalid payments",
            source="Validator",
            now_display=f"{ev.invalid_rate * 100:.1f}%"
            if ev.invalid_rate is not None
            else "Missing",
            normal_display="0.1%",
            points_to_attack=False,
            is_missing=ev.invalid_rate is None,
            missing_reason=ev.unavailable.get("invalid_rate", ""),
            first_mover=(ev.invalid_rate is not None and ev.invalid_rate >= 0.01),
            changed_at="10:14",
            series=_spark_series(0.10, 0.85 if (ev.invalid_rate or 0) >= 0.01 else 0.12, 16, 1),
        ),
        ConsoleEvidenceRow(
            key="alert_rate_ratio",
            label="Alert rate",
            source="Scorer",
            now_display=f"{ev.alert_rate_ratio:.1f}x"
            if ev.alert_rate_ratio is not None
            else "Missing",
            normal_display="1.0x",
            points_to_attack=possible_attack,
            is_missing=ev.alert_rate_ratio is None,
            missing_reason=ev.unavailable.get("alert_rate_ratio", ""),
            first_mover=(
                (ev.invalid_rate is None or ev.invalid_rate < 0.01)
                and ev.alert_rate_ratio is not None
                and ev.alert_rate_ratio >= 2.0
            ),
            changed_at="10:18",
            series=_spark_series(0.14, 0.82 if (ev.alert_rate_ratio or 0) >= 2.0 else 0.16, 22, 2),
        ),
        ConsoleEvidenceRow(
            key="top_account_share",
            label="Top ten accounts",
            source="Alerts",
            now_display=f"{ev.top_account_share * 100:.0f}%"
            if ev.top_account_share is not None
            else "Missing",
            normal_display="6%",
            points_to_attack=possible_attack,
            is_missing=ev.top_account_share is None,
            missing_reason=ev.unavailable.get("top_account_share", ""),
            first_mover=False,
            changed_at="10:25",
            series=_spark_series(0.12, 0.78 if (ev.top_account_share or 0) >= 0.3 else 0.14, 28, 3),
        ),
        ConsoleEvidenceRow(
            key="dbt_failed",
            label="Failed data tests",
            source="dbt",
            now_display=f"{ev.dbt_failed}" if ev.dbt_failed is not None else "Missing",
            normal_display="0",
            points_to_attack=False,
            is_missing=ev.dbt_failed is None,
            missing_reason=ev.unavailable.get("dbt_failed", "dbt_run_pending"),
            first_mover=False,
            changed_at="10:33",
            series=_spark_series(0.08, 0.86 if (ev.dbt_failed or 0) >= 1 else 0.09, 36, 4),
        ),
        ConsoleEvidenceRow(
            key="error_ratio",
            label="Error logs",
            source="Elasticsearch",
            now_display=f"{ev.error_ratio:.1f}x" if ev.error_ratio is not None else "Missing",
            normal_display="1.0x",
            points_to_attack=False,
            is_missing=ev.error_ratio is None,
            missing_reason=(
                "Elasticsearch did not answer"
                if ev.unavailable.get("error_ratio") == "elasticsearch_down"
                else ev.unavailable.get("error_ratio", "")
            ),
            first_mover=False,
            changed_at="",
            series=_spark_series(0.12, 0.80 if (ev.error_ratio or 0) >= 3.0 else 0.14, 24, 5),
        ),
    ]
    if ev.alerts_left is not None:  # only after a suspect release was replayed
        chance = f"{ev.share_left_chance * 100:.0f}%" if ev.share_left_chance is not None else "-"
        rows.insert(
            3,
            ConsoleEvidenceRow(
                key="share_left",
                label="Linked alerts, second look",
                source="Replay",
                now_display=f"{ev.share_left * 100:.0f}%"
                if ev.share_left is not None
                else "Missing",
                normal_display=chance if ev.share_left is not None else "Too few alerts",
                points_to_attack=possible_attack,
                is_missing=ev.share_left is None,
                missing_reason="Too few alerts are left to tell",
                first_mover=False,
                changed_at="",
                series=[],
            ),
        )
    if not has_timeline:
        # PostgreSQL keeps one value per window, so there is no curve or first change to draw.
        for row in rows:
            row.series = []
            row.changed_at = ""
    return rows


_REPAIR_DIFF_SPEC: dict[str, tuple[str, str, str, str]] = {
    "H1": (
        "config/scoring.yml",
        'active_model_version: "xgb-damaged-v1.1"',
        'active_model_version: "xgb-hi-small-v1.0"',
        "Revert damaged model",
    ),
    "H2": (
        "warehouse/models/revert_request.yml",
        "join_type: inner  # faulty dbt join",
        'revert_commit: "dbt-bad-join"',
        "Revert bad dbt change",
    ),
    "H3": (
        "adapters/payments.yml",
        'pay_currency: ["pay_currency"]',
        'pay_currency: ["pay_currency", "currency_paid"]',
        "Read the renamed field",
    ),
    "H4": (
        "adapters/payments.yml",
        "unit_conversions: []",
        'unit_conversions: [{field_name: "amount_paid", multiplier: "0.01"}]',
        "Normalize 100x currency unit",
    ),
    "H5": (
        "adapters/payments.yml",
        "content_dedup_enabled: false",
        "content_dedup_enabled: true",
        "Enable content deduplication",
    ),
    "H6": (
        ".github/workflows/h6-restart-scale.yml",
        "replicas: 1",
        "replicas: 2  # restart / scale target",
        "Restart / scale slow service",
    ),
}

_INCIDENT_TO_TEMPLATE: dict[str, str] = {
    "D1": "H1",
    "D2": "H2",
    "D3": "H1",
    "M3": "H1",
    "P1": "H3",
    "P2": "H4",
    "P3": "H5",
    "P4": "H3",
    "M1": "H3",
    "P5": "H6",
    "P6": "H6",
    "P7": "H6",
    "P8": "H6",
}


class PalamedesConsoleStore:
    """Interactive console state with optional PostgreSQL sync and deterministic sample fallback."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.database_url = os.environ.get("DATABASE_URL")
        self.incidents: dict[str, ConsoleIncidentView] = {}
        self.incident_meta: dict[str, dict[str, Any]] = {}
        self.alert_outage = False
        self.es_down = False
        self.component_overrides: dict[str, bool] = {}
        self.simulation_ids: list[str] = []
        self._simulation_numbers = itertools.count(1)
        self._simulation_lock = threading.Lock()
        self.next_sync_at = 0.0
        self._sync_lock = threading.Lock()
        self.seed_defaults()
        self.refresh()

    def _connect_pg(self) -> Any | None:
        if not self.database_url:
            return None
        try:
            return psycopg.connect(self.database_url, connect_timeout=2)
        except (OSError, psycopg.Error) as exc:
            _CONSOLE_LOG.log(
                "WARN", "pg_unavailable", "Falling back to sample store", error=str(exc)
            )
            return None

    def refresh(self) -> None:
        """Load live incidents at most every SYNC_SECONDS so new ones appear without a restart."""
        with self._sync_lock:
            if time.monotonic() < self.next_sync_at:
                return
            try:
                self.sync_from_postgres()
            except (OSError, psycopg.Error) as exc:
                _CONSOLE_LOG.log(
                    "WARN", "pg_sync_failed", "Could not load incidents", error=str(exc)
                )
            self.next_sync_at = time.monotonic() + SYNC_SECONDS

    def sync_from_postgres(self) -> int:
        """Load live incidents and repairs from PostgreSQL when DATABASE_URL is reachable."""
        conn = self._connect_pg()
        if conn is None:
            return 0
        loaded = 0
        try:
            cur = conn.cursor()
            live_repairs = load_live_repairs(conn)
            seals = seal_line(conn)
            cur.execute(
                """
                SELECT i.incident_id::text, i.opened_at, i.closed_at, i.trigger,
                       i.verdict, i.stage, i.reasons, i.failing_steps, i.feedback,
                       a.accepted_by, a.sent_at, e.metrics
                FROM ops.incidents i
                LEFT JOIN ops.alert_queue a
                  ON a.incident_id = i.incident_id AND a.action = 'create'
                LEFT JOIN LATERAL (
                  SELECT metrics FROM ops.evidence
                  WHERE incident_id = i.incident_id
                  ORDER BY window_start DESC LIMIT 1
                ) e ON true
                ORDER BY i.opened_at DESC
                LIMIT 50
                """
            )
            for (
                inc_id,
                opened_at,
                closed_at,
                trigger,
                verdict,
                stage,
                reasons_raw,
                steps_raw,
                feedback,
                accepted_by,
                sent_at,
                metrics_raw,
            ) in cur.fetchall():
                metrics = (
                    json.loads(metrics_raw)
                    if isinstance(metrics_raw, str)
                    else dict(metrics_raw or {})
                )
                ev = EvidenceRecord(
                    schema_version=int(metrics.get("schema_version", 1)),
                    window_start=opened_at,
                    window_end=opened_at + timedelta(hours=1),
                    score_jsd=metrics.get("score_jsd"),
                    alert_rate_ratio=metrics.get("alert_rate_ratio"),
                    volume_ratio=metrics.get("volume_ratio"),
                    mix_jsd=metrics.get("mix_jsd"),
                    top_account_share=metrics.get("top_account_share"),
                    invalid_rate=metrics.get("invalid_rate"),
                    duplicate_rate=metrics.get("duplicate_rate"),
                    lag_ratio=metrics.get("lag_ratio"),
                    error_ratio=metrics.get("error_ratio"),
                    dbt_failed=metrics.get("dbt_failed"),
                    release_recent=metrics.get("release_recent"),
                    missing_signal=metrics.get("missing_signal"),
                    alerts_removed=metrics.get("alerts_removed"),
                    alerts_left=metrics.get("alerts_left"),
                    share_left=metrics.get("share_left"),
                    share_left_chance=metrics.get("share_left_chance"),
                    unavailable=dict(metrics.get("unavailable", {})),
                )
                reasons = (
                    json.loads(reasons_raw)
                    if isinstance(reasons_raw, str)
                    else list(reasons_raw or [])
                )
                steps = (
                    json.loads(steps_raw) if isinstance(steps_raw, str) else list(steps_raw or [])
                )
                view = self._create_incident_view(
                    incident_id=inc_id,
                    opened_at=opened_at,
                    trigger=trigger,
                    evidence=ev,
                    stage=stage,
                    stage_line=f"{stage.capitalize()} diagnosis loaded from PostgreSQL ({verdict}).",
                    run_id=os.environ.get("PALAMEDES_RUN_ID", "r-local-01"),
                    accepted_by=accepted_by,
                    failing_steps=[str(s) for s in steps],
                    closed_at=closed_at,
                    diagnosis=(verdict, tuple(str(r) for r in reasons)),
                    delivered=sent_at is not None,
                    has_timeline=False,
                )
                view.feedback = feedback
                view.live_repair = live_repairs.get(inc_id)
                view.seal_line = seals
                self.incidents[inc_id] = view
                loaded += 1
        finally:
            conn.close()
        return loaded

    def _persist(self, incident_id: str, *statements: tuple[str, tuple[object, ...]]) -> bool:
        """Run writes for one stored incident and return whether they were saved."""
        if not _is_stored_incident(incident_id):
            return True  # samples and simulations live only in memory
        conn = self._connect_pg()
        if conn is None:
            return False
        try:
            cur = conn.cursor()
            for sql, params in statements:
                cur.execute(sql, params)
            conn.commit()
            return True
        except (OSError, psycopg.Error) as exc:
            _CONSOLE_LOG.log(
                "WARN",
                "pg_write_failed",
                "Could not persist console action",
                incident_id=incident_id,
                error=str(exc),
            )
            return False
        finally:
            conn.close()

    def persist_feedback(self, incident_id: str, feedback: str) -> bool:
        return self._persist(
            incident_id,
            (
                "UPDATE ops.incidents SET feedback = %s WHERE incident_id = %s::uuid",
                (feedback, incident_id),
            ),
        )

    def persist_accept(self, incident_id: str, accepted_by: str) -> bool:
        return self._persist(
            incident_id,
            (
                """
                UPDATE ops.alert_queue SET accepted_by = %s
                WHERE incident_id = %s::uuid AND action = 'create'
                """,
                (accepted_by, incident_id),
            ),
        )

    def persist_close(self, incident_id: str) -> bool:
        """Close the incident and queue closing its alert in the same transaction (F30)."""
        return self._persist(
            incident_id,
            (
                """
                UPDATE ops.incidents SET closed_at = now()
                WHERE incident_id = %s::uuid AND closed_at IS NULL
                """,
                (incident_id,),
            ),
            (
                """
                INSERT INTO ops.alert_queue (incident_id, action, payload)
                VALUES (%s::uuid, 'close', %s::jsonb)
                ON CONFLICT (incident_id, action) DO NOTHING
                """,
                (incident_id, json.dumps({"alias": incident_id})),
            ),
        )

    def export_pack(self, incident_id: str) -> Path:
        """Save an incident's deterministic replay pack under packs/<incident_id>/."""
        inc = self.incidents.get(incident_id)
        if inc is None:
            raise KeyError(f"Incident not found: {incident_id}")
        meta = self.incident_meta.get(incident_id)
        if meta is None:
            raise ValueError("Only injected incidents have a recipe to replay")
        pack = ReplayPack(
            pack_id=incident_id,
            incident_type=str(meta["incident_type"]),
            severity=str(meta["severity"]),
            seed=int(meta["seed"]),
            started_at="2022-09-06T10:14:00Z",
            duration_minutes=60,
            model_version="xgb-hi-small-v1.0",
            expected_verdict=inc.verdict,
            has_attack=inc.possible_attack or inc.verdict == "attack",
        )
        return save_replay_pack(pack, self.repo_root / "packs")

    def seed_defaults(self) -> None:
        """Populate realistic incidents matching the design system & testing scenarios."""
        self.incidents.clear()

        # 1. Main scenario M1 (inc-m1-seed7)
        t0 = datetime(2022, 9, 6, 10, 14, tzinfo=UTC)
        ev_m1 = build_evidence_record(
            RawWindowSignals(
                window_start=t0,
                window_end=t0 + timedelta(hours=1),
                score_jsd=0.21,
                alerts_count=271,
                payments_count=4350,
                normal_alert_rate=0.012,
                normal_volume=4300.0,
                mix_jsd=0.18,
                top_10_accounts_alerts=119,
                invalid_count=1348,
                duplicate_count=0,
                total_raw_count=4350,
                current_lag=11.0,
                normal_lag=10.0,
                error_count=None,
                normal_error_count=10.0,
                dbt_failed=2,
                release_recent=0,
                missing_signal=0,
                alerts_removed=0.0,
                source_failures={"error_ratio": "elasticsearch_down"},
            )
        )
        inc_m1 = self._create_incident_view(
            incident_id="inc-m1-seed7",
            opened_at=t0,
            trigger="invalid_rate",
            evidence=ev_m1,
            stage="final",
            stage_line="Final since 10:34. Invalid payments moved first, and two data tests agree.",
            run_id="r-20261227-m1-07",
            accepted_by="You (10:21)",
            failing_steps=["validator", "stg_transactions", "scorer"],
        )

        # Attach full Repair Gate evaluation using the real core gate & repair H3!
        before_adapter = AdapterConfig(
            accepted_schema_versions=(1,),
            field_aliases={"pay_currency": ("pay_currency",)},
        )
        after_adapter = AdapterConfig(
            accepted_schema_versions=(1,),
            field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
        )
        pack = ReplayPack(
            pack_id="sample-m1-seed7",
            incident_type="M1",
            severity="medium",
            seed=7,
            started_at="2022-09-06T10:14:00Z",
            duration_minutes=60,
            model_version="xgb-hi-small-v1.0",
            expected_verdict="pipeline_fault_and_possible_attack",
            has_attack=True,
            fault_variant="P4",
            attack_variant="A1",
        )
        good_gate = run_replay_gate(pack, [], before_adapter, after_adapter, after_alert_limit=0.72)
        bad_gate = run_replay_gate(pack, [], before_adapter, before_adapter, after_alert_limit=0.99)
        inc_m1.repair = {
            "template": "H3",
            "title": _REPAIR_DIFF_SPEC["H3"][3],
            "pr_url": PULLS_URL,
            "file": "adapters/payments.yml",
            "removed_line": 'pay_currency: ["pay_currency"]',
            "added_line": 'pay_currency: ["pay_currency", "currency_paid"]',
            "good_gate": {
                "passed": good_gate.passed,
                "checks": good_gate.checks,
                "before": good_gate.before,
                "after": good_gate.after,
            },
            "bad_gate": {
                "passed": bad_gate.passed,
                "checks": bad_gate.checks,
                "before": bad_gate.before,
                "after": bad_gate.after,
                "file": "config/scoring.yml",
                "removed_line": "alert_limit: 0.72",
                "added_line": "alert_limit: 0.99",
            },
        }
        self.incidents[inc_m1.incident_id] = inc_m1

        # 2. Bad release D1
        t_rel = datetime(2022, 9, 6, 6, 55, tzinfo=UTC)
        ev_rel = build_evidence_record(
            RawWindowSignals(
                window_start=t_rel,
                window_end=t_rel + timedelta(hours=1),
                score_jsd=0.29,
                alerts_count=198,
                payments_count=4100,
                normal_alert_rate=0.012,
                normal_volume=4100.0,
                mix_jsd=0.02,
                top_10_accounts_alerts=14,
                invalid_count=2,
                duplicate_count=0,
                total_raw_count=4100,
                current_lag=9.0,
                normal_lag=10.0,
                error_count=10,
                normal_error_count=10.0,
                dbt_failed=0,
                release_recent=1,
                missing_signal=0,
                alerts_removed=0.92,
                source_failures={},
            )
        )
        inc_rel = self._create_incident_view(
            incident_id="inc-d1-release",
            opened_at=t_rel,
            trigger="drift",
            evidence=ev_rel,
            stage="final",
            stage_line="Final since 07:12. Model 1.4 went live at 06:50; on 1.3, 92% of extra alerts vanish.",
            run_id="r-20261227-d1-12",
            accepted_by="You (07:01)",
            failing_steps=["scorer", "model:xgb-damaged-v1.1"],
            releases_nearby=[
                {
                    "part": "model",
                    "old_version": "xgb-hi-small-v1.0",
                    "new_version": "xgb-damaged-v1.1",
                    "released_at": "06:50 UTC",
                }
            ],
        )
        self.incidents[inc_rel.incident_id] = inc_rel

        # 3. Sales rush R3
        t_rush = datetime(2022, 9, 6, 1, 30, tzinfo=UTC)
        ev_rush = build_evidence_record(
            RawWindowSignals(
                window_start=t_rush,
                window_end=t_rush + timedelta(hours=1),
                score_jsd=0.04,
                alerts_count=142,
                payments_count=12800,
                normal_alert_rate=0.012,
                normal_volume=4100.0,
                mix_jsd=0.03,
                top_10_accounts_alerts=11,
                invalid_count=4,
                duplicate_count=0,
                total_raw_count=12800,
                current_lag=12.0,
                normal_lag=10.0,
                error_count=9,
                normal_error_count=10.0,
                dbt_failed=0,
                release_recent=0,
                missing_signal=0,
                alerts_removed=0.0,
                source_failures={},
            )
        )
        inc_rush = self._create_incident_view(
            incident_id="inc-r3-payday",
            opened_at=t_rush,
            trigger="alert_count",
            evidence=ev_rush,
            stage="final",
            stage_line="Final since 02:05. Volume tripled while alert rate remained normal.",
            run_id="r-20261227-r3-19",
            accepted_by=None,
            closed_at=t_rush + timedelta(minutes=85),
        )
        self.incidents[inc_rush.incident_id] = inc_rush

        # 4. Pure attack A1
        t_atk = datetime(2022, 9, 4, 14, 5, tzinfo=UTC)
        ev_atk = build_evidence_record(
            RawWindowSignals(
                window_start=t_atk,
                window_end=t_atk + timedelta(hours=1),
                score_jsd=0.19,
                alerts_count=214,
                payments_count=4050,
                normal_alert_rate=0.012,
                normal_volume=4000.0,
                mix_jsd=0.04,
                top_10_accounts_alerts=148,
                invalid_count=3,
                duplicate_count=0,
                total_raw_count=4050,
                current_lag=10.0,
                normal_lag=10.0,
                error_count=10,
                normal_error_count=10.0,
                dbt_failed=0,
                release_recent=0,
                missing_signal=0,
                alerts_removed=0.0,
                source_failures={},
            )
        )
        inc_atk = self._create_incident_view(
            incident_id="inc-a1-fanout",
            opened_at=t_atk,
            trigger="drift",
            evidence=ev_atk,
            stage="final",
            stage_line="Final since 14:40. Data is clean; 69% of alerts hit ten accounts.",
            run_id="r-20261227-a1-11",
            accepted_by="You (14:07)",
            closed_at=t_atk + timedelta(minutes=75),
        )
        self.incidents[inc_atk.incident_id] = inc_atk

        for sample_id, recipe in (
            ("inc-m1-seed7", "M1"),
            ("inc-d1-release", "D1"),
            ("inc-r3-payday", "R3"),
            ("inc-a1-fanout", "A1"),
        ):
            self.incident_meta[sample_id] = {
                "incident_type": recipe,
                "severity": "medium",
                "seed": 7,
            }

    def _create_incident_view(
        self,
        incident_id: str,
        opened_at: datetime,
        trigger: str,
        evidence: EvidenceRecord,
        stage: str,
        stage_line: str,
        run_id: str,
        accepted_by: str | None = None,
        closed_at: datetime | None = None,
        failing_steps: list[str] | None = None,
        releases_nearby: list[dict[str, str]] | None = None,
        diagnosis: tuple[str, tuple[str, ...]] | None = None,
        delivered: bool = True,
        has_timeline: bool = True,
    ) -> ConsoleIncidentView:
        # PostgreSQL answers in its own time zone, and the page says UTC.
        opened_at = opened_at.astimezone(UTC)
        closed_at = closed_at.astimezone(UTC) if closed_at else None
        # A stored diagnosis wins: recomputing it could hide an attack found in an earlier window.
        verdict, reasons = diagnosis or decide(evidence)
        title, obj, ground, possible_attack = _verdict_presentation(verdict)
        base_verdict = verdict.replace("_and_possible_attack", "")
        team, priority = ROUTES.get(base_verdict, ("fraud", "P3"))
        if possible_attack:
            team, priority = "fraud", "P1"

        inc_rec = IncidentRecord(
            incident_id=uuid4(),
            opened_at=opened_at,
            closed_at=closed_at,
            trigger=trigger,
            verdict=verdict,
            stage=stage,
            confidence=0.94,
            reasons=reasons,
            failing_steps=tuple(failing_steps or ()),
        )
        summary = summarize_incident_plain_language(inc_rec, evidence)
        share = evidence.top_account_share
        share_text = (
            "How many alerts hit the same ten accounts is unknown."
            if share is None
            else f"{int(share * 100)}% of alerts hit the same ten accounts."
        )
        atk_note = f"{share_text} A person must check." if possible_attack else ""

        if closed_at is not None:
            alert_status = f"{priority} alert, closed at {closed_at.strftime('%H:%M')}."
        elif accepted_by:
            alert_status = f"{priority} alert, sent once. Accepted by {accepted_by}."
        elif not delivered:
            alert_status = f"{priority} alert, not delivered yet. It stays in the queue."
        elif priority == "P4":
            alert_status = "P4 alert logged. Nobody called."
        else:
            alert_status = f"{priority} alert, sent once. Waiting for acceptance."

        return ConsoleIncidentView(
            incident_id=incident_id,
            opened_at=opened_at.strftime("%Y-%m-%d %H:%M UTC"),
            closed_at=closed_at.strftime("%Y-%m-%d %H:%M UTC") if closed_at else None,
            trigger=trigger,
            verdict=verdict,
            verdict_display=title,
            verdict_object=obj,
            verdict_ground=ground,
            possible_attack=possible_attack,
            possible_attack_note=atk_note,
            stage=stage,
            stage_line=stage_line,
            priority=priority,
            team=team,
            reasons=list(reasons),
            failing_steps=list(failing_steps or ()),
            feedback=None,
            run_id=run_id,
            kibana_url=_kibana_link(run_id, opened_at, opened_at + timedelta(hours=1)),
            alert_status_text=alert_status,
            accepted_by=accepted_by,
            alert_sent=delivered and not self.alert_outage,
            alert_closed=closed_at is not None,
            summary_text=summary,
            evidence_rows=_build_evidence_rows(evidence, verdict, has_timeline),
            releases_nearby=releases_nearby or [],
        )

    def simulate_incident(
        self,
        incident_type: str,
        severity: str = "medium",
        seed: int = 7,
        es_down: bool = False,
    ) -> ConsoleIncidentView:
        """Run an interactive simulation through injector + palamedes core and register it."""
        started = datetime(2022, 9, 6, 10, 14, tzinfo=UTC)
        batch = inject_incident(
            incident_type=incident_type,
            severity=severity,
            seed=seed,
            started_at=started,
            log_path=None,
        )
        adapter = AdapterConfig(
            accepted_schema_versions=(1,),
            field_aliases={"pay_currency": ("pay_currency",)},
        )
        valid_count = 0
        invalid_count = 0
        dup_count = 0
        seen_ids: set[str] = set()
        alerts_count = 0
        alert_accounts: list[tuple[str, str]] = []
        kept_accounts: list[tuple[str, str]] = []  # the older version raises these too

        for raw in batch.events:
            res = validate_and_adapt_event(raw, adapter, started)
            if res.rejected is not None:
                invalid_count += 1
                continue
            assert res.event is not None
            eid = str(res.event.event_id)
            if eid in seen_ids:
                dup_count += 1
                continue
            seen_ids.add(eid)
            valid_count += 1

            is_atk = eid in batch.attack_event_ids
            high_amt = float(res.event.amount_paid) > 100_000.0
            bad_model = bool(batch.service_controls.get("bad_model_alert_multiplier"))
            bad_limit = bool(batch.service_controls.get("alert_limit_override"))
            if is_atk or high_amt or bad_model or bad_limit:
                alerts_count += 1
                alert_accounts.append((res.event.from_account, res.event.to_account))
                if is_atk or high_amt:
                    kept_accounts.append(alert_accounts[-1])

        top_10 = count_alerts_touching_top_accounts(alert_accounts)

        lag_ratio = float(batch.service_controls.get("lag_ratio_override", 1.0))
        dbt_failed = int(batch.service_controls.get("dbt_failed", 0))
        missing_sig = int(batch.service_controls.get("missing_signal", 0))
        alerts_removed = float(batch.service_controls.get("alerts_removed", 0.0))

        signals = RawWindowSignals(
            window_start=started,
            window_end=started + timedelta(hours=1),
            score_jsd=0.22 if alerts_count > 20 else 0.03,
            alerts_count=alerts_count,
            payments_count=max(valid_count, 1),
            normal_alert_rate=0.012,
            normal_volume=600.0,
            mix_jsd=0.17 if invalid_count > 0 else 0.03,
            top_10_accounts_alerts=top_10,
            invalid_count=invalid_count,
            duplicate_count=dup_count,
            total_raw_count=max(len(batch.events), 1),
            current_lag=lag_ratio * 10.0,
            normal_lag=10.0,
            error_count=None if es_down else 10,
            normal_error_count=10.0,
            dbt_failed=dbt_failed,
            release_recent=1 if batch.release_events else 0,
            missing_signal=missing_sig,
            alerts_removed=alerts_removed,
            source_failures={"error_ratio": "elasticsearch_down"} if es_down else {},
            second_look=second_look(kept_accounts, calm_alert_pairs(seed, started))
            if batch.release_events
            else None,
        )
        ev = build_evidence_record(signals)
        graph = build_default_platform_graph()
        statuses = {
            "validator": classify_node_heartbeat(
                "validator", 600.0, 600.0, error_count=invalid_count
            ),
            "scorer": classify_node_heartbeat("scorer", 600.0, 600.0 / max(lag_ratio, 1.0)),
            "filebeat": classify_node_heartbeat(
                "filebeat", 100.0, 0.0 if missing_sig >= 1 else 100.0
            ),
        }
        steps = [s.node_id for s in rank_failing_steps(graph, statuses, symptom_node="tx.scored")]

        inc_id = f"sim-{incident_type.lower()}-s{seed}-{next(self._simulation_numbers)}"
        view = self._create_incident_view(
            incident_id=inc_id,
            opened_at=started,
            trigger="invalid_rate" if invalid_count > 10 else "drift",
            evidence=ev,
            stage="final",
            stage_line=f"Simulated {incident_type} ({severity}, seed={seed}). Evidence measured across {len(batch.events)} events.",
            run_id=f"r-sim-{incident_type.lower()}-{seed}",
            failing_steps=steps,
            releases_nearby=[
                {
                    "part": str(r["part"]),
                    "old_version": str(r["old_version"]),
                    "new_version": str(r["new_version"]),
                    "released_at": str(r["released_at"]),
                }
                for r in batch.release_events
            ],
        )

        # Build repair preview when technical fault applies
        if view.verdict.startswith(("pipeline_fault", "bad_release")):
            pack = ReplayPack(
                pack_id=inc_id,
                incident_type=incident_type,
                severity=severity,
                seed=seed,
                started_at=started.isoformat(),
                duration_minutes=60,
                model_version="xgb-hi-small-v1.0",
                expected_verdict=view.verdict,
                has_attack=bool(batch.attack_event_ids),
            )
            after_adapter = AdapterConfig(
                accepted_schema_versions=(1,),
                field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
            )
            good_gate = run_replay_gate(pack, [], adapter, after_adapter)
            tpl = _INCIDENT_TO_TEMPLATE.get(incident_type, "H3")
            diff_file, rem_line, add_line, diff_title = _REPAIR_DIFF_SPEC[tpl]
            view.repair = {
                "template": tpl,
                "title": diff_title,
                "pr_url": PULLS_URL,
                "file": diff_file,
                "removed_line": rem_line,
                "added_line": add_line,
                "good_gate": {
                    "passed": good_gate.passed,
                    "checks": good_gate.checks,
                    "before": good_gate.before,
                    "after": good_gate.after,
                },
                "bad_gate": {
                    "passed": False,
                    "checks": {
                        "problem_is_gone": True,
                        "attack_still_found": False,
                        "no_data_lost": True,
                        "old_incidents_pass": True,
                    },
                    "before": good_gate.before,
                    "after": {**good_gate.after, "attack_recall": 0.0, "false_alerts": 0},
                    "file": "config/scoring.yml",
                    "removed_line": "alert_limit: 0.72",
                    "added_line": "alert_limit: 0.99",
                },
            }

        with self._simulation_lock:
            self.incidents[inc_id] = view
            self.incident_meta[inc_id] = {
                "incident_type": incident_type,
                "severity": severity,
                "seed": seed,
            }
            self.simulation_ids.append(inc_id)
            if len(self.simulation_ids) > MAX_SIMULATIONS:
                oldest = self.simulation_ids.pop(0)
                self.incidents.pop(oldest, None)
                self.incident_meta.pop(oldest, None)
        return view

    def component_names(self) -> set[str]:
        return {stop["name"] for lane in self.system_lanes() for stop in lane["stops"]}

    def system_lanes(self) -> list[dict[str, Any]]:
        """Return the 4-lane pipeline health model for the /system page."""
        lanes_raw = [
            (
                "Payments",
                [
                    (
                        "Replayer",
                        "1,400 / sec",
                        "Streams stored payments in time order.",
                        "Stream stops; restarts from last offset.",
                    ),
                    (
                        "Validator",
                        "31% invalid",
                        "Checks schema, maps aliases, counts repeats.",
                        "Events wait in Kafka. None are lost.",
                    ),
                    (
                        "Scorer",
                        "Model v1.0",
                        "Computes causal graph features and scores.",
                        "Consumer lag grows; no scores are lost.",
                    ),
                    (
                        "Sink",
                        "84k rows/hr",
                        "Writes payments and scores idempotently.",
                        "Retries safely; duplicates are ignored.",
                    ),
                    (
                        "PostgreSQL",
                        "Healthy",
                        "Stores payments, scores, incidents, repairs.",
                        "Sink pauses; Kafka retains events.",
                    ),
                ],
            ),
            (
                "Evidence",
                [
                    (
                        "dbt & Airflow",
                        "2 failed tests",
                        "Builds staging, intermediate and mart tables.",
                        "Verdict stays preliminary until dbt completes.",
                    ),
                    (
                        "Filebeat",
                        "8 services",
                        "Ships JSON service logs (never injector logs).",
                        "Log evidence shows Missing, not zero.",
                    ),
                    (
                        "Elasticsearch",
                        "Down (sim)" if self.es_down else "Healthy",
                        "Indexes logs and OpenTelemetry traces.",
                        "Log evidence marked Missing; other signals still decide.",
                    ),
                    (
                        "Kibana",
                        "Ready",
                        "Visualizes pipeline health and run_id logs.",
                        "Console keeps working; Kibana links unavailable.",
                    ),
                ],
            ),
            (
                "Verdict",
                [
                    (
                        "Drift detector",
                        "JSD 0.21",
                        "SAMM score divergence without labels.",
                        "Four other triggers still open incidents.",
                    ),
                    (
                        "Collector",
                        "60 / hr",
                        "Joins all 13 metrics per window.",
                        "Incident stays open as undetermined.",
                    ),
                    (
                        "Classifier",
                        f"{sum(1 for i in self.incidents.values() if not i.closed_at)} open",
                        "Names cause with reasons; never hides attacks.",
                        "Simple rules take over automatically.",
                    ),
                    (
                        "Notifier",
                        "Queue 0",
                        "One JSM alert per incident with escalation.",
                        "Outage delays alerts without stopping detection.",
                    ),
                ],
            ),
            (
                "Release",
                [
                    (
                        "Fix bot",
                        "H1-H7 ready",
                        "Proposes template PRs within allowed paths.",
                        "Human writes the fix manually.",
                    ),
                    (
                        "Replay gate",
                        "4 checks",
                        "Blocks fixes that weaken attack recall.",
                        "Merge is blocked until all checks pass.",
                    ),
                    (
                        "GitHub Approval",
                        "Required",
                        "Only place where a release is approved.",
                        "Nothing deploys to Kind.",
                    ),
                    (
                        "Kind Cluster",
                        "v1.0.0",
                        "Runs local services with auto-rollback.",
                        "Previous version keeps serving.",
                    ),
                ],
            ),
        ]

        result: list[dict[str, Any]] = []
        for lane_name, stops in lanes_raw:
            cut = False
            stop_objs = []
            for name, val, job, fail in stops:
                is_off = self.component_overrides.get(
                    name, name == "Elasticsearch" and self.es_down
                )
                state = "silent" if is_off else ("waiting" if cut else "normal")
                if is_off:
                    cut = True
                stop_objs.append(
                    {
                        "name": name,
                        "value": "Silent"
                        if is_off
                        else ("Nothing arriving" if state == "waiting" else val),
                        "job": job,
                        "fail": fail,
                        "state": state,
                    }
                )
            result.append({"name": lane_name, "stops": stop_objs})
        return result
