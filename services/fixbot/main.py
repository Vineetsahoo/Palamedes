"""Fix bot service entrypoint (proposes least-privilege template PRs when PALAMEDES_LIVE=1)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

from palamedes.repair import RepairContext
from palamedes.rollback import Fix, read_fix
from palamedes.schema import EvidenceRecord, IncidentRecord
from services.common import JsonLogger, ShutdownFlag
from services.common.bus import create_kafka_consumer, open_postgres_connection
from services.fixbot.github_client import GitHubAppPRClient
from services.fixbot.handler import build_fix_pull_request
from services.fixbot.settings import FixbotSettings


def _exact_fix(inc_payload: dict[str, Any], logger: JsonLogger) -> Fix | None:
    """The fix for the release that the classifier saw, when it saw both versions."""
    release = inc_payload.get("release")
    if not isinstance(release, dict):
        return None
    try:
        return read_fix({"incident_id": str(inc_payload["incident_id"]), **release})
    except ValueError as exc:
        logger.log("WARN", "release_unclear", "No rollback proposed", reason=str(exc))
        return None


def _store(
    conn: Any,
    incident_id: str,
    template: str,
    summary: str,
    *,
    branch: str | None = None,
    pull_request: str | None = None,
    fix: Fix | None = None,
) -> str:
    """Save a proposal once. A later call can only add the pull request."""
    repair_id = str(uuid5(UUID(incident_id), template))
    report = {"summary": summary, "recorded_at": datetime.now(UTC).isoformat()}
    if branch:
        report["branch"] = branch
    conn.cursor().execute(
        """
        INSERT INTO ops.repairs (
          repair_id, incident_id, template, pull_request, gate_passed, gate_report,
          fix, fix_fingerprint
        )
        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
        ON CONFLICT (repair_id) DO UPDATE SET
          pull_request = coalesce(EXCLUDED.pull_request, ops.repairs.pull_request)
        """,
        (
            repair_id,
            incident_id,
            template,
            pull_request,
            None,
            json.dumps(report),
            json.dumps(fix.as_dict()) if fix else None,
            fix.fingerprint if fix else None,
        ),
    )
    conn.commit()
    return repair_id


def process_incident_for_fix(
    conn: Any,
    inc_payload: dict[str, Any],
    settings: FixbotSettings,
    logger: JsonLogger,
) -> str | None:
    """Inspect an incident from ops.incidents, propose a validated repair, and store in ops.repairs."""
    inc_id_str = str(inc_payload.get("incident_id", ""))
    verdict = str(inc_payload.get("verdict", ""))
    if not inc_id_str or not verdict.startswith(("pipeline_fault", "bad_release")):
        return None

    cur = conn.cursor()
    cur.execute(
        "SELECT metrics FROM ops.evidence WHERE incident_id = %s::uuid ORDER BY window_start DESC LIMIT 1",
        (inc_id_str,),
    )
    row = cur.fetchone()
    if not row:
        return None
    metrics = json.loads(row[0]) if isinstance(row[0], str) else dict(row[0])
    ws = datetime.fromisoformat(str(metrics["window_start"]))
    we = datetime.fromisoformat(str(metrics["window_end"]))

    evidence = EvidenceRecord(
        schema_version=int(metrics.get("schema_version", 1)),
        window_start=ws,
        window_end=we,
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
        release_recent=int(metrics.get("release_recent") or 0),
        missing_signal=metrics.get("missing_signal"),
        alerts_removed=metrics.get("alerts_removed"),
        release_growth=metrics.get("release_growth"),
        share_left=metrics.get("share_left"),
        unavailable=dict(metrics.get("unavailable", {})),
    )
    incident = IncidentRecord(
        incident_id=UUID(inc_id_str),
        opened_at=ws,
        closed_at=None,
        trigger=str(inc_payload.get("trigger", "invalid_rate")),
        verdict=verdict,  # type: ignore[arg-type]
        stage="final" if inc_payload.get("stage") == "final" else "preliminary",
        confidence=0.95,
        reasons=tuple(str(r) for r in inc_payload.get("reasons", [])),
        failing_steps=tuple(str(s) for s in inc_payload.get("failing_steps", [])),
    )
    fix = _exact_fix(inc_payload, logger) if verdict.startswith("bad_release") else None
    rollback_id: str | None = None
    if fix is not None:
        # The signed rollback comes first. It needs neither GitHub nor a settings file here,
        # because the scorer checks it against the versions that it runs.
        rollback_id = _store(conn, inc_id_str, "H1", str(fix), fix=fix)
        logger.log("INFO", "rollback_proposed", str(fix), incident_id=inc_id_str)
    ctx = RepairContext(
        incident=incident,
        evidence=evidence,
        active_model_version=fix.bad.model if fix else "",
        previous_model_version=fix.good.model if fix else None,
        active_alert_limit=fix.bad.alert_limit if fix else None,
        previous_alert_limit=fix.good.alert_limit if fix else None,
        observed_alias_pair=("pay_currency", "currency_paid")
        if (evidence.invalid_rate or 0.0) >= 0.01
        else None,
    )
    built = build_fix_pull_request(ctx, settings.repo_root)
    if built is None:
        if fix is not None:
            logger.log(
                "WARN",
                "no_pull_request",
                "The settings file here is not the one of this release, so a person has to change it",
                incident_id=inc_id_str,
            )
        return rollback_id
    proposal, branch_name, pr_body = built

    repair_id = str(uuid5(UUID(inc_id_str), proposal.template))
    pr_url: str | None = f"local-branch://{branch_name}"
    if settings.fixbot_app_key and "/" in settings.github_repo:
        cur.execute(
            "SELECT pull_request FROM ops.repairs "
            "WHERE repair_id = %s::uuid AND pull_request LIKE 'http%%'",
            (repair_id,),
        )
        if cur.fetchone():
            return repair_id  # every window updates the incident; one pull request is enough
        gh = GitHubAppPRClient(settings.github_repo, settings.fixbot_app_key)
        try:
            pr_res = gh.create_branch_and_pr(
                proposal=proposal,
                branch_name=branch_name,
                pr_title=f"fix({proposal.template}): remediate {inc_id_str[:8]}",
                pr_body=pr_body,
            )
        except OSError as exc:  # urllib errors and timeouts; the next incident update retries
            conn.rollback()
            logger.log(
                "WARN",
                "github_unavailable",
                "Could not open the pull request",
                incident_id=inc_id_str,
                error=str(exc),
            )
            return rollback_id
        pr_url = str(pr_res.get("html_url", pr_url))

    repair_id = _store(
        conn,
        inc_id_str,
        proposal.template,
        proposal.diff_summary,
        branch=branch_name,
        pull_request=pr_url,
        fix=fix if proposal.template == "H1" else None,
    )
    logger.log(
        "INFO",
        "repair_proposed",
        "Recorded validated fix proposal",
        incident_id=inc_id_str,
        template=proposal.template,
    )
    return repair_id


def run() -> None:
    settings = FixbotSettings()
    logger = JsonLogger("fixbot", run_id=settings.run_id)
    shutdown = ShutdownFlag()
    shutdown.install()
    logger.log("INFO", "fixbot_started", "Fix bot initialized with branch/PR-only scope")

    if os.environ.get("PALAMEDES_LIVE") == "1":
        conn = open_postgres_connection(settings.database_url)
        consumer = create_kafka_consumer(
            [settings.incidents_topic],
            settings.kafka_bootstrap,
            group_id="palamedes-fixbot",
        )
        try:
            while not shutdown.stop_requested:
                for msg in consumer:
                    if shutdown.stop_requested:
                        break
                    payload = msg.value if isinstance(msg.value, dict) else {}
                    process_incident_for_fix(conn, payload, settings, logger)
                    consumer.commit()
        finally:
            consumer.close()
            conn.close()
            logger.log("INFO", "fixbot_stopped", "Fix bot shut down cleanly")


if __name__ == "__main__":
    run()
