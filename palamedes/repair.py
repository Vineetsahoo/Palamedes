"""Template-based repair proposals H1-H7 with strict path and safety guards (F21, N9)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import PurePosixPath
from uuid import UUID, uuid5

from palamedes.schema import EvidenceRecord, IncidentRecord, RepairProposal

ALLOWED_REPAIR_PREFIXES: tuple[str, ...] = (
    "adapters/",
    "config/",
    "warehouse/models/",
)

FORBIDDEN_CONFIG_KEYS: frozenset[str] = frozenset(
    {
        "alert_limit",
        "top_account_share_threshold",
        "ignore_accounts",
        "drop_invalid_rows",
    }
)


@dataclass(frozen=True)
class RepairContext:
    """Structured context available to the fix bot (never raw logs or truth schema)."""

    incident: IncidentRecord
    evidence: EvidenceRecord
    active_model_version: str
    previous_model_version: str | None = None
    active_alert_limit: float | None = None
    previous_alert_limit: float | None = None
    observed_alias_pair: tuple[str, str] | None = None
    wrong_unit_multiplier: Decimal | None = None
    affected_window: tuple[datetime, datetime] | None = None
    suspect_commit_sha: str | None = None
    target_service: str | None = None


def _setting(text: str, key: str) -> str | None:
    """The value of one top-level setting, as it is written in the file."""
    for line in text.splitlines():
        name, colon, value = line.partition(":")
        if colon and name == key:
            return value.split("#")[0].strip()
    return None


def _with_setting(text: str, key: str, value: str) -> str:
    return "".join(
        f"{key}: {value}\n" if line.partition(":")[0] == key else line
        for line in text.splitlines(keepends=True)
    )


def limit_goes_back(before: str, after: str) -> bool:
    """True when the alert limit stays, or returns to the limit that the file itself names.

    A repair may undo a release. It may never invent a limit, because a higher one hides attacks.
    """
    old, new = _setting(before, "alert_limit"), _setting(after, "alert_limit")
    return new == old or (new is not None and new == _setting(before, "previous_alert_limit"))


def is_allowed_repair_path(rel_path: str) -> bool:
    """Check that a path sits strictly inside adapters/, config/, or warehouse/models/."""
    normalized = rel_path.replace("\\", "/").removeprefix("./")
    if ".." in PurePosixPath(normalized).parts:
        return False
    return any(normalized.startswith(prefix) for prefix in ALLOWED_REPAIR_PREFIXES)


def validate_repair_proposal(
    proposal: RepairProposal,
    baseline_files: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Verify a repair proposal touches only allowed paths and never weakens attack detection."""
    if proposal.template not in {"H1", "H2", "H3", "H4", "H5", "H6", "H7"}:
        return False, f"Unsupported template: {proposal.template}"

    for path_key, content in proposal.file_changes.items():
        if not is_allowed_repair_path(path_key):
            return False, f"Forbidden path outside repair scope: {path_key}"
        lowered = content.lower()
        for forbidden in FORBIDDEN_CONFIG_KEYS:
            if forbidden == "alert_limit":
                continue
            if forbidden in lowered:
                return False, f"Forbidden setting modification detected: {forbidden}"
        if "alert_limit:" in lowered:
            if proposal.template != "H1":
                return False, "Repair must never modify alert_limit"
            if (
                baseline_files is not None
                and path_key in baseline_files
                and not limit_goes_back(baseline_files[path_key], content)
            ):
                return False, "Repair may only return alert_limit to the one before the release"
    return True, "ok"


def _deterministic_repair_id(incident_id: UUID, template: str) -> UUID:
    ns = UUID("c7e09f10-3f4a-4b02-9a1c-665544332211")
    return uuid5(ns, f"{incident_id}:{template}")


def propose_repair(
    ctx: RepairContext,
    current_files: Mapping[str, str],
) -> RepairProposal | None:
    """Select an approved repair template H1-H7 from structured evidence only.

    Returns None if no template applies safely or if the cause is attack/sales_rush/undetermined.
    """
    verdict = ctx.incident.verdict
    if verdict in ("attack", "sales_rush", "undetermined"):
        return None

    # H1: Bad model release -> revert active_model_version to previous_model_version
    if verdict.startswith("bad_release") and ctx.previous_model_version:
        scoring_path = "config/scoring.yml"
        old_text = current_files.get(scoring_path, "")
        updated = old_text
        if _setting(old_text, "active_model_version") == f'"{ctx.active_model_version}"':
            updated = _with_setting(
                updated, "active_model_version", f'"{ctx.previous_model_version}"'
            )
        # The limit goes back only to the one that the file names as the limit before the release.
        named = _setting(old_text, "previous_alert_limit")
        if (
            ctx.previous_alert_limit is not None
            and named not in (None, "null")
            and float(str(named)) == ctx.previous_alert_limit
        ):
            updated = _with_setting(updated, "alert_limit", str(named))
        if updated != old_text:
            updated = _with_setting(updated, "previous_model_version", "null")
            updated = _with_setting(updated, "previous_alert_limit", "null")
            what = f"{ctx.active_model_version} to {ctx.previous_model_version}"
            if ctx.previous_alert_limit is not None and ctx.active_alert_limit is not None:
                what += f", alert limit {ctx.active_alert_limit:g} to {ctx.previous_alert_limit:g}"
            return RepairProposal(
                repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H1"),
                incident_id=ctx.incident.incident_id,
                template="H1",
                target_path=scoring_path,
                diff_summary=f"Go back from {what}",
                file_changes={scoring_path: updated},
            )

    # H2: Bad dbt change -> propose revert metadata on warehouse/models/
    if (
        verdict.startswith("bad_release")
        and ctx.evidence.dbt_failed
        and ctx.evidence.dbt_failed >= 1
        and ctx.suspect_commit_sha
    ):
        note_path = "warehouse/models/revert_request.yml"
        content = (
            f"# Template H2 revert request\n"
            f'revert_commit: "{ctx.suspect_commit_sha}"\n'
            f'incident_id: "{ctx.incident.incident_id}"\n'
        )
        return RepairProposal(
            repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H2"),
            incident_id=ctx.incident.incident_id,
            template="H2",
            target_path=note_path,
            diff_summary=f"Revert dbt commit {ctx.suspect_commit_sha}",
            file_changes={note_path: content},
        )

    # H3: Renamed field -> add alias mapping in adapters/payments.yml
    if ctx.observed_alias_pair is not None and (
        ctx.evidence.invalid_rate is not None and ctx.evidence.invalid_rate >= 0.01
    ):
        canonical, alias = ctx.observed_alias_pair
        adapter_path = "adapters/payments.yml"
        old_text = current_files.get(adapter_path, "")
        marker = f'  {canonical}:\n    - "{canonical}"'
        replacement = f'  {canonical}:\n    - "{canonical}"\n    - "{alias}"'
        if marker in old_text and f'"{alias}"' not in old_text:
            updated = old_text.replace(marker, replacement, 1)
            return RepairProposal(
                repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H3"),
                incident_id=ctx.incident.incident_id,
                template="H3",
                target_path=adapter_path,
                diff_summary=f"Map renamed field {alias} -> {canonical} in {adapter_path}",
                file_changes={adapter_path: updated},
            )

    # H4: Wrong unit -> add time-bounded conversion rule in adapters/payments.yml
    if ctx.wrong_unit_multiplier is not None and ctx.affected_window is not None:
        adapter_path = "adapters/payments.yml"
        old_text = current_files.get(adapter_path, "")
        start_iso = ctx.affected_window[0].isoformat()
        end_iso = ctx.affected_window[1].isoformat()
        rule_block = (
            "unit_conversions:\n"
            f'  - field_name: "amount_paid"\n'
            f'    start_time: "{start_iso}"\n'
            f'    end_time: "{end_iso}"\n'
            f'    multiplier: "{ctx.wrong_unit_multiplier}"'
        )
        if "unit_conversions: []" in old_text:
            updated = old_text.replace("unit_conversions: []", rule_block, 1)
            return RepairProposal(
                repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H4"),
                incident_id=ctx.incident.incident_id,
                template="H4",
                target_path=adapter_path,
                diff_summary=f"Apply {ctx.wrong_unit_multiplier}x conversion for {start_iso}..{end_iso}",
                file_changes={adapter_path: updated},
            )

    # H5: Duplicates -> enable content-based duplicate removal in adapters/payments.yml
    if ctx.evidence.duplicate_rate is not None and ctx.evidence.duplicate_rate >= 0.01:
        adapter_path = "adapters/payments.yml"
        old_text = current_files.get(adapter_path, "")
        if "content_dedup_enabled: false" in old_text:
            updated = old_text.replace(
                "content_dedup_enabled: false", "content_dedup_enabled: true", 1
            )
            return RepairProposal(
                repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H5"),
                incident_id=ctx.incident.incident_id,
                template="H5",
                target_path=adapter_path,
                diff_summary="Enable content_dedup_enabled in adapters/payments.yml",
                file_changes={adapter_path: updated},
            )

    # H6: Slow or stopped service -> approved workflow run
    if (ctx.evidence.lag_ratio is not None and ctx.evidence.lag_ratio >= 3.0) or (
        ctx.evidence.missing_signal is not None and ctx.evidence.missing_signal >= 1
    ):
        svc = ctx.target_service or "scorer"
        return RepairProposal(
            repair_id=_deterministic_repair_id(ctx.incident.incident_id, "H6"),
            incident_id=ctx.incident.incident_id,
            template="H6",
            target_path=".github/workflows/h6-restart-scale.yml",
            diff_summary=f"Workflow dispatch: restart or scale service {svc}",
            file_changes={},
        )

    return None


def build_h7_rescore_proposal(incident_id: UUID) -> RepairProposal:
    """Create H7 workflow proposal to rescore affected payments after a repair lands."""
    return RepairProposal(
        repair_id=_deterministic_repair_id(incident_id, "H7"),
        incident_id=incident_id,
        template="H7",
        target_path=".github/workflows/h7-rescore.yml",
        diff_summary=f"Rescore affected window for incident {incident_id} as revision + 1",
        file_changes={},
    )


def format_pr_body(
    incident: IncidentRecord,
    evidence: EvidenceRecord,
    proposal: RepairProposal,
    gate_checks: Mapping[str, bool] | None = None,
    failing_steps: Sequence[str] = (),
) -> str:
    """Render PR markdown using structured evidence numbers and field names only."""
    lines = [
        f"## Automated Repair Proposal ({proposal.template})",
        "",
        f"- **Incident ID:** `{incident.incident_id}`",
        f"- **Verdict:** `{incident.verdict}` ({incident.stage})",
        f"- **Reasons:** {', '.join(incident.reasons) if incident.reasons else 'none'}",
        f"- **Failing step(s):** {', '.join(failing_steps) if failing_steps else 'not_ranked'}",
        f"- **Proposed change:** {proposal.diff_summary}",
        "",
        "### Measured Evidence Snapshot",
        f"- `score_jsd`: {evidence.score_jsd if evidence.score_jsd is not None else 'Missing'}",
        f"- `alert_rate_ratio`: {evidence.alert_rate_ratio if evidence.alert_rate_ratio is not None else 'Missing'}",
        f"- `top_account_share`: {evidence.top_account_share if evidence.top_account_share is not None else 'Missing'}",
        f"- `invalid_rate`: {evidence.invalid_rate if evidence.invalid_rate is not None else 'Missing'}",
        f"- `duplicate_rate`: {evidence.duplicate_rate if evidence.duplicate_rate is not None else 'Missing'}",
        f"- `dbt_failed`: {evidence.dbt_failed if evidence.dbt_failed is not None else 'Missing'}",
        f"- `alerts_removed`: {evidence.alerts_removed if evidence.alerts_removed is not None else 'Missing'}",
        f"- `release_growth`: {evidence.release_growth if evidence.release_growth is not None else 'Missing'}",
        f"- `share_left`: {evidence.share_left if evidence.share_left is not None else 'Missing'}",
    ]
    if gate_checks is not None:
        lines.extend(["", "### Replay Gate Checks"])
        for check_name, passed in gate_checks.items():
            lines.append(f"- `{check_name}`: {'PASS' if passed else 'FAIL'}")
    return "\n".join(lines)
