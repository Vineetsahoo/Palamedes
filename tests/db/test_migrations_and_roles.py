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
