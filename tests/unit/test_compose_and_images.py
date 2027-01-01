"""Static checks that Compose, Docker images, and deploy manifests can work when started."""

from __future__ import annotations

import importlib.util
import json
import shlex
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

COMPOSE: dict[str, Any] = yaml.safe_load(Path("docker-compose.yml").read_text(encoding="utf-8"))
SERVICES: dict[str, Any] = COMPOSE["services"]


@pytest.mark.parametrize("profile", ["core", "replay", "elt", "logs", "stream", "ops"])
def test_every_profile_includes_its_dependencies(profile: str) -> None:
    enabled = {name for name, svc in SERVICES.items() if profile in svc["profiles"]}
    for name in enabled:
        missing = set(SERVICES[name].get("depends_on", {})) - enabled
        assert not missing, f"profile {profile}: {name} needs {missing}"


def test_kafka_advertises_an_address_containers_can_reach() -> None:
    env = SERVICES["kafka"]["environment"]
    advertised = dict(item.split("://", 1) for item in env["KAFKA_ADVERTISED_LISTENERS"].split(","))
    for name, svc in SERVICES.items():
        bootstrap = svc.get("environment", {}).get("KAFKA_BOOTSTRAP")
        if bootstrap:
            assert bootstrap in advertised.values(), name
    assert "127.0.0.1:9092" in advertised.values()


@pytest.mark.parametrize("service", ["sink", "classifier", "notifier", "fixbot", "repairer"])
def test_database_services_install_the_postgres_driver(service: str) -> None:
    assert "psycopg" in Path(f"services/{service}/Dockerfile").read_text(encoding="utf-8")


def test_scorer_model_in_the_image_is_not_hidden_by_a_mount() -> None:
    assert not any("/app/models" in str(v) for v in SERVICES["scorer"].get("volumes", []))


def test_detector_state_survives_restarts_and_is_writable() -> None:
    assert any(str(v).endswith(":/app/data") for v in SERVICES["detector"].get("volumes", []))
    dockerfile = Path("services/detector/Dockerfile").read_text(encoding="utf-8")
    assert "chown 10001 data" in dockerfile


def test_application_services_restart_after_a_failure() -> None:
    for name, svc in SERVICES.items():
        if "build" in svc:
            assert svc.get("restart") == "on-failure", name


def test_filebeat_input_excludes_injector_logs_where_filestream_reads_it() -> None:
    cfg = yaml.safe_load(Path("elk/filebeat/filebeat.yml").read_text(encoding="utf-8"))
    for item in cfg["filebeat.inputs"]:
        assert item["type"] == "filestream"
        assert item["prospector.scanner.exclude_files"] == [".*injector.*"]


def test_chaos_start_applies_only_the_selected_experiment() -> None:
    path = Path("palamedes-deploy/chaos/run_chaos.py")
    spec = importlib.util.spec_from_file_location("run_chaos_selection", path)
    assert spec is not None and spec.loader is not None
    chaos = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(chaos)

    (command,) = chaos.build_kubectl_commands("start", "kill-scorer")
    assert command[-2:] == ["-l", "palamedes.dev/experiment=kill-scorer"]
    manifest = path.with_name("experiments.yaml").read_text(encoding="utf-8")
    for doc in yaml.safe_load_all(manifest):
        assert doc["metadata"]["labels"]["palamedes.dev/experiment"] == doc["metadata"]["name"]


def test_kind_console_is_published_on_the_mapped_node_port() -> None:
    overlay = Path("palamedes-deploy/overlays/local")
    kind = yaml.safe_load((overlay / "kind-config.yaml").read_text(encoding="utf-8"))
    node_port = kind["nodes"][0]["extraPortMappings"][0]["containerPort"]
    kustomization = yaml.safe_load((overlay / "kustomization.yaml").read_text(encoding="utf-8"))
    ops = [op for p in kustomization["patches"] for op in yaml.safe_load(p["patch"])]
    assert {"op": "replace", "path": "/spec/type", "value": "NodePort"} in ops
    assert any(op["path"] == "/spec/ports/0/nodePort" and op["value"] == node_port for op in ops)


def test_dbt_role_can_upsert_its_run_results() -> None:
    sql = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(Path("warehouse/migrations").glob("*.sql"))
    )
    assert "GRANT UPDATE ON ops.dbt_runs TO palamedes_dbt;" in sql


def test_kafka_listeners_do_not_name_the_meta_address() -> None:
    """Kafka 3.9 advertises the controller listener too and refuses to start on 0.0.0.0."""
    assert "0.0.0.0" not in SERVICES["kafka"]["environment"]["KAFKA_LISTENERS"]


def test_otel_health_check_uses_a_program_its_image_has() -> None:
    assert SERVICES["otel-collector"]["healthcheck"]["test"][:2] == ["CMD", "/otelcol-contrib"]


def test_console_can_write_exported_packs() -> None:
    dockerfile = Path("console/Dockerfile").read_text(encoding="utf-8")
    assert "COPY --chown=10001 packs ./packs" in dockerfile


APP_SERVICES = {name: svc for name, svc in SERVICES.items() if "build" in svc}


@pytest.mark.parametrize("name", sorted(APP_SERVICES))
def test_application_containers_drop_privileges(name: str) -> None:
    svc = APP_SERVICES[name]
    assert svc["cap_drop"] == ["ALL"]
    assert svc["security_opt"] == ["no-new-privileges:true"]
    assert svc["read_only"] is (name != "console")  # the console exports replay packs


def test_services_do_not_use_the_database_as_superuser() -> None:
    users = [
        s["environment"]["DATABASE_URL"]
        for s in APP_SERVICES.values()
        if "DATABASE_URL" in s["environment"]
    ]
    assert len(users) == 6
    assert all(url.endswith("?options=-c%20role%3Dpalamedes_app") for url in users)


def test_service_logs_reach_filebeat() -> None:
    for name, svc in APP_SERVICES.items():
        assert "service_logs:/app/logs" in svc["volumes"], name
        assert svc["environment"]["PALAMEDES_LOG_DIR"] == "/app/logs"
    assert "service_logs:/var/log/palamedes:ro" in SERVICES["filebeat"]["volumes"]


def test_log_index_accepts_extra_fields_and_is_installed_before_logstash() -> None:
    template = json.loads(Path("elk/elasticsearch/index-template.json").read_text(encoding="utf-8"))
    assert template["template"]["mappings"]["dynamic"] is False
    assert (
        SERVICES["logstash"]["depends_on"]["elasticsearch-setup"]["condition"]
        == "service_completed_successfully"
    )


def test_images_install_the_versions_pinned_in_pyproject() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    groups = [project["dependencies"], *project["optional-dependencies"].values()]
    pins = {p.split("==")[0].lower(): p for group in groups for p in group if "==" in p}
    dockerfiles = [Path("console/Dockerfile"), *sorted(Path("services").glob("*/Dockerfile"))]
    for dockerfile in dockerfiles:
        text = dockerfile.read_text(encoding="utf-8")
        (line,) = [ln for ln in text.splitlines() if "pip install" in ln]
        for package in shlex.split(line.split("--no-cache-dir")[1]):
            assert package == pins[package.split("==")[0].lower()], f"{dockerfile}: {package}"


def test_docker_build_context_leaves_out_secrets_and_history() -> None:
    ignored = Path(".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {".env", ".git", ".venv", "data"} <= set(ignored)


def test_kubernetes_pods_drop_privileges() -> None:
    base = Path("palamedes-deploy/base")
    pods = [
        doc["spec"]["template"]["spec"]
        for name in ("deployment-console.yaml", "deployment-services.yaml")
        for doc in yaml.safe_load_all((base / name).read_text(encoding="utf-8"))
        if doc["kind"] == "Deployment"
    ]
    assert len(pods) == 10
    for pod in pods:
        assert pod["automountServiceAccountToken"] is False
        (container,) = pod["containers"]
        assert container["securityContext"]["allowPrivilegeEscalation"] is False
        assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}


def test_ci_secret_scan_sees_the_whole_history() -> None:
    ci = yaml.safe_load(Path(".github/workflows/ci.yml").read_text(encoding="utf-8"))
    assert ci["jobs"]["checks"]["steps"][0]["with"]["fetch-depth"] == 0


def test_only_the_repairer_can_read_the_private_seal_key() -> None:
    holders = {
        n for n, s in APP_SERVICES.items() if "seal_private:/app/seal-private" in s["volumes"]
    }
    assert holders == {"repairer"}
    assert "seal_public:/app/seal-public:ro" in APP_SERVICES["console"]["volumes"]


@pytest.mark.parametrize("service", ["scorer", "repairer"])
def test_both_services_that_check_signatures_see_the_same_people(service: str) -> None:
    assert "./config/approvers:/app/config/approvers:ro" in APP_SERVICES[service]["volumes"]
    dockerfile = Path(f"services/{service}/Dockerfile").read_text(encoding="utf-8")
    assert "cryptography==" in dockerfile and "pqcrypto==" in dockerfile
