"""Unit tests for Fixbot GitHub App client (N9), Chaos Mesh runner (19.1), and release checks (20.4)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from palamedes.schema import RepairProposal
from scripts.release_check import (
    verify_chaos_manifests,
    verify_localhost_bindings,
    verify_workflows,
)
from scripts.secret_scan import scan_git_history
from services.fixbot.github_client import GitHubAppPRClient


def _load_chaos_module() -> object:
    spec = importlib.util.spec_from_file_location(
        "run_chaos", Path("palamedes-deploy/chaos/run_chaos.py")
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_chaos_runner_generates_start_stop_cleanup_commands() -> None:
    chaos = _load_chaos_module()
    start_cmds = chaos.build_kubectl_commands("start", "all")  # type: ignore[attr-defined]
    assert start_cmds[0][:3] == ["kubectl", "apply", "-f"]

    stop_cmds = chaos.build_kubectl_commands("cleanup", "all")  # type: ignore[attr-defined]
    assert len(stop_cmds) == 3
    assert all(cmd[:2] == ["kubectl", "delete"] for cmd in stop_cmds)


def test_fixbot_github_client_blocks_forbidden_paths_before_api_call() -> None:
    client = GitHubAppPRClient(repo="owner/palamedes", installation_token="tok-test")
    bad_proposal = RepairProposal(
        repair_id=uuid4(),
        incident_id=uuid4(),
        template="H3",
        target_path=".github/workflows/ci.yml",
        diff_summary="attempt workflow tamper",
        file_changes={".github/workflows/ci.yml": "malicious"},
    )
    with pytest.raises(PermissionError):
        client.create_branch_and_pr(bad_proposal, "fix/bad", "Bad PR", "Body")


def test_fixbot_github_client_creates_branch_and_pr_for_allowed_adapter() -> None:
    client = GitHubAppPRClient(repo="owner/palamedes", installation_token="tok-test")
    good_proposal = RepairProposal(
        repair_id=uuid4(),
        incident_id=uuid4(),
        template="H3",
        target_path="adapters/payments.yml",
        diff_summary="Map currency_paid -> pay_currency",
        file_changes={"adapters/payments.yml": "schema_version: 1\n"},
    )

    calls: list[tuple[str, str]] = []

    def fake_request(method: str, path: str, _body: object = None) -> dict[str, object]:
        calls.append((method, path))
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "deadbeef1234"}}
        if "contents/adapters/payments.yml" in path:
            return {"sha": "blobsha5678"}
        if path.endswith("/pulls"):
            return {"html_url": "https://github.com/owner/palamedes/pull/99", "number": 99}
        return {}

    with patch.object(client, "_request", side_effect=fake_request):
        pr = client.create_branch_and_pr(good_proposal, "fix/h3-1234", "Fix H3", "Evidence body")
    assert pr["number"] == 99
    assert ("POST", "/repos/owner/palamedes/git/refs") in calls
    assert ("PUT", "/repos/owner/palamedes/contents/adapters/payments.yml") in calls
    assert ("POST", "/repos/owner/palamedes/pulls") in calls


def test_github_app_manifest_has_least_privilege_only() -> None:
    manifest = json.loads(Path("scripts/github-app-manifest.json").read_text(encoding="utf-8"))
    perms = manifest["default_permissions"]
    assert set(perms.keys()) == {"contents", "pull_requests", "metadata"}
    assert "workflows" not in perms
    assert "administration" not in perms
    assert "deployments" not in perms


def test_all_workflows_pass_security_pinning_and_permissions() -> None:
    assert verify_workflows(Path(".github/workflows")) == []
    assert verify_workflows(Path("palamedes-deploy/.github/workflows")) == []
    _ = datetime.now(UTC)


def test_openshift_overlay_strips_uid_and_argocd_manifest_targets_local() -> None:
    import shutil
    import subprocess

    import yaml  # type: ignore[import-untyped]

    argo = yaml.safe_load(
        Path("palamedes-deploy/argocd/application.yaml").read_text(encoding="utf-8")
    )
    assert argo["kind"] == "Application"
    assert argo["spec"]["source"]["path"] == "overlays/local"

    ocp_dir = Path("palamedes-deploy/overlays/openshift")
    assert (ocp_dir / "kustomization.yaml").exists()
    if shutil.which("kubectl") is not None:
        proc = subprocess.run(
            ["kubectl", "kustomize", str(ocp_dir)],
            capture_output=True,
            text=True,
            check=True,
        )
        docs = [d for d in yaml.safe_load_all(proc.stdout) if d]
        deployments = [d for d in docs if d.get("kind") == "Deployment"]
        assert len(deployments) == 10
        for dep in deployments:
            sec = dep["spec"]["template"]["spec"]["securityContext"]
            assert "runAsUser" not in sec
            assert sec["runAsNonRoot"] is True
            assert sec["seccompProfile"]["type"] == "RuntimeDefault"


def test_h6_restart_scale_and_h7_rescore_revision_history(tmp_path: Path) -> None:
    from injector.mixed import inject_incident
    from palamedes.schema import AdapterConfig
    from scripts.h6_restart_scale import build_h6_commands
    from scripts.rescore_incident import persist_rescored_rows, rescore_raw_events

    assert build_h6_commands("scorer", "restart") == [
        ["kubectl", "rollout", "restart", "deployment/local-palamedes-scorer", "-n", "palamedes"]
    ]
    with pytest.raises(ValueError):
        build_h6_commands("unknown-svc", "restart")

    batch = inject_incident("M1", severity="easy", seed=7, log_path=None)
    fixed_adapter = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    rev2_rows = rescore_raw_events(
        batch.events,
        adapter=fixed_adapter,
        model_dir=tmp_path / "models",
        revision=2,
    )
    assert len(rev2_rows) > 0
    assert all(row["revision"] == 2 for row in rev2_rows)

    class _ScoreConn:
        def __init__(self) -> None:
            self.rows: list[tuple[object, ...]] = []
            self.commits = 0

        def execute(self, _sql: str, params: tuple[object, ...]) -> None:
            self.rows.append(params)

        def commit(self) -> None:
            self.commits += 1

    conn = _ScoreConn()
    written = persist_rescored_rows(conn, rev2_rows)
    assert written == len(rev2_rows)
    assert conn.commits == written


def test_security_release_invariants_git_history_bindings_and_chaos() -> None:
    from scripts.release_check import verify_dependencies

    assert Path("CONTRIBUTING.md").exists()
    assert scan_git_history(Path(".")) == []
    assert verify_localhost_bindings(Path(".")) == []
    assert verify_chaos_manifests(Path(".")) == []
    assert verify_dependencies() == []


def test_dockerfiles_copy_only_git_tracked_sources() -> None:
    """CI builds from a clean checkout, so COPY must never rely on ignored files like models/."""
    dockerfiles = [Path("console/Dockerfile"), *sorted(Path("services").glob("*/Dockerfile"))]
    assert len(dockerfiles) == 10
    for dockerfile in dockerfiles:
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if not parts or parts[0] != "COPY" or parts[1].startswith("--from="):
                continue
            for source in (part for part in parts[1:-1] if not part.startswith("--")):
                tracked = subprocess.run(
                    ["git", "ls-files", "--", source],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                assert tracked.strip(), f"{dockerfile} copies untracked path: {source}"
