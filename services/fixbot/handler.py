"""Fix bot handler: builds least-privilege template PRs without ever touching forbidden paths or merging."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from palamedes.repair import (
    RepairContext,
    format_pr_body,
    propose_repair,
    validate_repair_proposal,
)
from palamedes.schema import RepairProposal

FORBIDDEN_BOT_ACTIONS: frozenset[str] = frozenset(
    {"merge_pr", "approve_release", "deploy_cluster", "edit_workflow"}
)


class LeastPrivilegeTokenError(PermissionError):
    """Raised when a caller attempts an action outside the fix bot's GitHub App permissions."""


def assert_bot_action_allowed(action: str) -> None:
    """Enforce N9: fix bot may only create branches and pull requests."""
    if action in FORBIDDEN_BOT_ACTIONS or action not in {"create_branch", "open_pull_request"}:
        raise LeastPrivilegeTokenError(f"Fix bot token does not allow action: {action}")


def build_fix_pull_request(
    ctx: RepairContext,
    repo_root: Path,
    gate_checks: Mapping[str, bool] | None = None,
) -> tuple[RepairProposal, str, str] | None:
    """Generate a validated RepairProposal plus (branch_name, pr_body)."""
    candidate_paths = [
        "config/scoring.yml",
        "adapters/payments.yml",
    ]
    current_files: dict[str, str] = {}
    for rel in candidate_paths:
        full = repo_root / rel
        if full.exists():
            current_files[rel] = full.read_text(encoding="utf-8")

    proposal = propose_repair(ctx, current_files)
    if proposal is None:
        return None

    ok, reason = validate_repair_proposal(proposal, baseline_files=current_files)
    if not ok:
        raise ValueError(f"Unsafe repair proposal rejected: {reason}")

    branch_name = f"fix/{proposal.template.lower()}-{str(ctx.incident.incident_id)[:8]}"
    pr_body = format_pr_body(
        incident=ctx.incident,
        evidence=ctx.evidence,
        proposal=proposal,
        gate_checks=gate_checks,
        failing_steps=ctx.incident.failing_steps,
    )
    return proposal, branch_name, pr_body
