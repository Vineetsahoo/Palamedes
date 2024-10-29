"""Airflow DAG running dbt build every 5 minutes (5 simulated hours at 60x) and storing run_results.json."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

try:
    from airflow import DAG
    from airflow.operators.python import PythonOperator
except ImportError:  # Allow importing module in environments without Airflow installed
    DAG = None  # type: ignore[assignment]
    PythonOperator = None  # type: ignore[assignment]


DBT_PROJECT_DIR = Path(os.environ.get("PALAMEDES_WAREHOUSE_DIR", "/opt/palamedes/warehouse"))


def persist_dbt_run(conn: Any, record: dict[str, object]) -> None:
    """Persist dbt run evidence row into PostgreSQL ops.dbt_runs (Task 4.3)."""
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO ops.dbt_runs (run_id, executed_at, status, failed_count, run_results)
        VALUES (%s, %s, %s, %s, %s::jsonb)
        ON CONFLICT (run_id) DO UPDATE SET
          executed_at = EXCLUDED.executed_at,
          status = EXCLUDED.status,
          failed_count = EXCLUDED.failed_count,
          run_results = EXCLUDED.run_results
        """,
        (
            str(record["run_id"]),
            str(record["executed_at"]),
            str(record["status"]),
            int(record["failed_count"]),  # type: ignore[arg-type]
            json.dumps(record.get("run_results", {})),
        ),
    )
    conn.commit()


def run_dbt_and_store_results(run_id: str | None = None) -> dict[str, object]:
    """Execute dbt build and persist run_results.json summary for the evidence collector."""
    cmd = [
        "dbt",
        "build",
        "--project-dir",
        str(DBT_PROJECT_DIR),
        "--profiles-dir",
        str(DBT_PROJECT_DIR),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    results_path = DBT_PROJECT_DIR / "target" / "run_results.json"
    failed_count = 0
    payload: dict[str, object] = {}
    if results_path.exists():
        payload = json.loads(results_path.read_text(encoding="utf-8"))
        for entry in payload.get("results", []):
            if isinstance(entry, dict) and entry.get("status") in ("fail", "error"):
                failed_count += 1

    if proc.returncode != 0 and failed_count == 0:
        failed_count = 1  # dbt itself crashed, so the results on disk are missing or stale

    evidence_out = DBT_PROJECT_DIR / "target" / "latest_dbt_evidence.json"
    evidence_out.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "run_id": run_id or f"dbt-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
        "executed_at": datetime.now(UTC).isoformat(),
        "status": "fail" if (proc.returncode != 0 or failed_count > 0) else "pass",
        "failed_count": failed_count,
        "returncode": proc.returncode,
        "run_results": payload,
    }
    evidence_out.write_text(json.dumps(record, indent=2), encoding="utf-8")

    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        try:
            import psycopg

            with psycopg.connect(dsn, connect_timeout=3) as conn:
                persist_dbt_run(conn, record)
        except (ImportError, OSError):
            pass

    return record


if DAG is not None and PythonOperator is not None:
    default_args = {
        "owner": "palamedes",
        "depends_on_past": False,
        "retries": 1,
        "retry_delay": timedelta(seconds=30),
    }

    with DAG(
        dag_id="palamedes_dbt_elt",
        default_args=default_args,
        description="Build dbt warehouse layers and store test results as pipeline evidence",
        schedule=timedelta(minutes=5),
        start_date=datetime(2026, 1, 1, tzinfo=UTC),
        catchup=False,
        tags=["palamedes", "elt"],
    ) as dag:
        build_task = PythonOperator(
            task_id="dbt_build_and_store_evidence",
            python_callable=run_dbt_and_store_results,
        )
