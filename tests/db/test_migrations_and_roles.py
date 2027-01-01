"""Database schema and least-privilege role permission tests (DATABASE.md)."""

from __future__ import annotations

from pathlib import Path


def test_initial_migration_enforces_schemas_tables_and_role_isolation() -> None:
    sql = Path("warehouse/migrations/0001_initial_schema.sql").read_text(encoding="utf-8")
    for required in (
        "CREATE TABLE IF NOT EXISTS raw.transactions",
        "CREATE TABLE IF NOT EXISTS ops.scores",
        "CREATE TABLE IF NOT EXISTS ops.incidents",
        "CREATE TABLE IF NOT EXISTS ops.evidence",
        "CREATE TABLE IF NOT EXISTS ops.releases",
        "CREATE TABLE IF NOT EXISTS ops.repairs",
        "CREATE TABLE IF NOT EXISTS ops.alert_queue",
        "CREATE TABLE IF NOT EXISTS truth.injections",
        "REVOKE ALL ON SCHEMA truth FROM palamedes_app;",
        "REVOKE ALL ON SCHEMA truth FROM palamedes_dbt;",
        "REVOKE SELECT ON truth.injections FROM palamedes_injector;",
    ):
        assert required in sql


def test_dbt_models_and_tests_preserve_truth_isolation_and_grants() -> None:
    from scripts.db_migrate import list_migration_files

    migrations = list_migration_files(Path("warehouse/migrations"))
    assert [m.name for m in migrations] == [
        "0001_initial_schema.sql",
        "0002_dbt_run_upsert_grant.sql",
        "0003_live_repair.sql",
    ]

    sql_files = list(Path("warehouse/models").rglob("*.sql")) + list(
        Path("warehouse/tests").rglob("*.sql")
    )
    assert len(sql_files) >= 6
    for sql_file in sql_files:
        text = sql_file.read_text(encoding="utf-8")
        assert "truth." not in text.lower(), f"dbt SQL must never access truth schema: {sql_file}"
        assert "is_laundering" not in text.lower(), f"label column forbidden in dbt SQL: {sql_file}"

    dbt_proj = Path("warehouse/dbt_project.yml").read_text(encoding="utf-8")
    assert "palamedes_app" in dbt_proj and "palamedes_eval" in dbt_proj
