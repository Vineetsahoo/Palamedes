"""Least-privilege GitHub App PR client for the Fix Bot (Task 17.2, N9)."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any

from palamedes.repair import is_allowed_repair_path, validate_repair_proposal
from palamedes.schema import RepairProposal
from services.fixbot.handler import assert_bot_action_allowed


class GitHubAppPRClient:
    """Creates branches and pull requests using a scoped installation token only."""

    def __init__(
        self, repo: str, installation_token: str, api_base: str = "https://api.github.com"
    ) -> None:
        self.repo = repo
        self.token = installation_token
        self.api_base = api_base.rstrip("/")

    def _request(
        self, method: str, path: str, body: Mapping[str, object] | None = None
    ) -> Any:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{self.api_base}{path}",
            data=data,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}

    def create_branch_and_pr(
        self,
        proposal: RepairProposal,
        branch_name: str,
        pr_title: str,
        pr_body: str,
        base_branch: str = "main",
        baseline_files: Mapping[str, str] | None = None,
    ) -> dict[str, object]:
        """Validate path scope, create branch, commit allowed files, and open PR."""
        assert_bot_action_allowed("create_branch")
        assert_bot_action_allowed("open_pull_request")
        ok, reason = validate_repair_proposal(proposal, baseline_files=baseline_files)
        if not ok:
            raise PermissionError(f"Repair proposal blocked before GitHub API call: {reason}")
        for rel_path in proposal.file_changes:
            if not is_allowed_repair_path(rel_path):
                raise PermissionError(f"Disallowed repair path: {rel_path}")

        ref_doc = self._request("GET", f"/repos/{self.repo}/git/ref/heads/{base_branch}")
        base_sha = str(ref_doc["object"]["sha"])

        try:
            self._request(
                "POST",
                f"/repos/{self.repo}/git/refs",
                {"ref": f"refs/heads/{branch_name}", "sha": base_sha},
            )
        except urllib.error.HTTPError as exc:
            if exc.code != 422:  # 422: the branch exists from an earlier interrupted attempt
                raise

        for rel_path, content in proposal.file_changes.items():
            existing = self._request(
                "GET", f"/repos/{self.repo}/contents/{rel_path}?ref={branch_name}"
            )
            encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
            self._request(
                "PUT",
                f"/repos/{self.repo}/contents/{rel_path}",
                {
                    "message": f"fix(repair): apply template {proposal.template} for {proposal.incident_id}",
                    "content": encoded,
                    "sha": existing["sha"],
                    "branch": branch_name,
                },
            )

        try:
            created = self._request(
                "POST",
                f"/repos/{self.repo}/pulls",
                {
                    "title": pr_title,
                    "head": branch_name,
                    "base": base_branch,
                    "body": pr_body,
                },
            )
        except urllib.error.HTTPError as exc:
            if exc.code != 422:
                raise
            # 422 can mean an interrupted attempt already opened this pull request
            owner = self.repo.split("/")[0]
            found = self._request(
                "GET", f"/repos/{self.repo}/pulls?head={owner}:{branch_name}&state=all"
            )
            if not found:
                raise
            created = found[0]
        return dict(created)
