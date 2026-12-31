"""Approved H7 incident rescoring script producing revision + 1 scores (F25, Stage 17.4)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evaluation.pack import load_replay_pack
from evaluation.train import train_and_save_model
from injector.mixed import inject_incident
from palamedes.model import CanaryConfig, load_model
from palamedes.schema import AdapterConfig, validate_and_adapt_event
from services.common import load_adapter_config, load_yaml_config
from services.scorer.handler import ScorerProcessor
from services.sink.handler import write_score_idempotent


def rescore_raw_events(
    raw_events: list[dict[str, object]],
    adapter: AdapterConfig,
    model_dir: Path = Path("models"),
    scoring_config_path: Path = Path("config/scoring.yml"),
    revision: int = 2,
) -> list[dict[str, object]]:
    """Re-adapt and rescore events under an updated adapter/model with incremented revision."""
    cfg = load_yaml_config(scoring_config_path) if scoring_config_path.exists() else {}
    active_ver = str(cfg.get("active_model_version", "xgb-hi-small-v1.0"))
    if not (model_dir / f"{active_ver}.meta.json").exists():
        model, _ = train_and_save_model(model_dir=model_dir, seed=42)
    else:
        model = load_model(model_dir, active_ver)

    processor = ScorerProcessor(
        active_model=model,
        canary_config=CanaryConfig(active_version=model.metadata.model_version),
        revision=revision,
    )
    now_wall = datetime.now(UTC)
    rescored: list[dict[str, object]] = []
    for raw in raw_events:
        res = validate_and_adapt_event(raw, adapter, now_wall)
        if res.event is None:
            continue
        rescored.extend(processor.score_event(res.event))
    return rescored


def persist_rescored_rows(conn: Any, scored_rows: list[dict[str, object]]) -> int:
    """Write revision + 1 scores into ops.scores without overwriting prior revisions (F25)."""
    for row in scored_rows:
        write_score_idempotent(conn, row)
    return len(scored_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rescore affected transactions for an incident")
    parser.add_argument("--incident-id", default="sample-m1-seed7")
    parser.add_argument("--revision", type=int, default=2)
    parser.add_argument("--packs-dir", default="packs")
    args = parser.parse_args()

    adapter = (
        load_adapter_config(Path("adapters/payments.yml"))
        if Path("adapters/payments.yml").exists()
        else AdapterConfig(accepted_schema_versions=(1,))
    )

    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        import psycopg  # type: ignore[import-not-found]

        with psycopg.connect(dsn, autocommit=False) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT t.event_id::text, t.event_time, t.from_bank, t.from_account,
                       t.to_bank, t.to_account, t.amount_paid::text, t.pay_currency,
                       t.amount_recv::text, t.recv_currency, t.pay_format
                FROM raw.transactions t
                JOIN ops.incidents i ON t.event_time BETWEEN i.opened_at - interval '1 hour'
                                                         AND coalesce(i.closed_at, i.opened_at + interval '1 hour')
                WHERE i.incident_id::text = %s OR %s = 'sample-m1-seed7'
                ORDER BY t.event_time ASC
                LIMIT 5000
                """,
                (args.incident_id, args.incident_id),
            )
            raw_events = [
                {
                    "event_id": r[0],
                    "schema_version": 1,
                    "event_time": r[1].isoformat(),
                    "from_bank": r[2],
                    "from_account": r[3],
                    "to_bank": r[4],
                    "to_account": r[5],
                    "amount_paid": r[6],
                    "pay_currency": r[7],
                    "amount_received": r[8],
                    "receiving_currency": r[9],
                    "pay_format": r[10],
                }
                for r in cur.fetchall()
            ]
            rescored = rescore_raw_events(raw_events, adapter=adapter, revision=args.revision)
            written = persist_rescored_rows(conn, rescored)
            print(
                json.dumps(
                    {
                        "incident_id": args.incident_id,
                        "revision": args.revision,
                        "rescored": written,
                    }
                )
            )
            return

    # Offline fallback: rescore matching replay pack
    pack_dir = Path(args.packs_dir) / args.incident_id
    if not pack_dir.exists():
        pack_dir = Path(args.packs_dir) / "sample-m1-seed7"
    pack = load_replay_pack(pack_dir)
    batch = inject_incident(
        pack.incident_type, severity=pack.severity, seed=pack.seed, log_path=None
    )
    rescored = rescore_raw_events(batch.events, adapter=adapter, revision=args.revision)
    print(
        json.dumps(
            {
                "incident_id": args.incident_id,
                "mode": "offline_pack",
                "revision": args.revision,
                "rescored": len(rescored),
            }
        )
    )


if __name__ == "__main__":
    main()
