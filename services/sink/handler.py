"""Idempotent database sink handler (ON CONFLICT DO NOTHING, commit offset after DB commit)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol


class DbConnection(Protocol):
    """Minimal DBAPI-like protocol so sink tests work with Postgres or in-memory fakes."""

    def execute(self, sql: str, params: tuple[object, ...]) -> None: ...
    def commit(self) -> None: ...


INSERT_TX_SQL = """
INSERT INTO raw.transactions (
    event_id, event_time, from_bank, from_account, to_bank, to_account,
    amount_paid, pay_currency, amount_recv, recv_currency, pay_format
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO NOTHING
"""

INSERT_SCORE_SQL = """
INSERT INTO ops.scores (
    event_id, revision, event_time, score, is_alert, model_version, is_shadow,
    release_id, older_version, older_score, older_is_alert
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id, revision, model_version) DO NOTHING
"""


def insert_transaction(conn: DbConnection, event: Mapping[str, object]) -> None:
    """Insert one validated event without committing."""
    params = (
        event["event_id"],
        event["event_time"],
        event["from_bank"],
        event["from_account"],
        event["to_bank"],
        event["to_account"],
        event["amount_paid"],
        event["pay_currency"],
        event["amount_received"],
        event["receiving_currency"],
        event["pay_format"],
    )
    conn.execute(INSERT_TX_SQL, params)


def insert_score(conn: DbConnection, score: Mapping[str, object]) -> None:
    """Insert one score revision without committing or overwriting prior revisions."""
    params = (
        score["event_id"],
        int(score.get("revision", 1)),
        score["event_time"],
        float(score["score"]),
        bool(score["is_alert"]),
        score["model_version"],
        bool(score.get("is_shadow", False)),
        score.get("release_id"),
        score.get("older_version"),
        score.get("older_score"),
        score.get("older_is_alert"),
    )
    conn.execute(INSERT_SCORE_SQL, params)


def write_transaction_idempotent(conn: DbConnection, event: Mapping[str, object]) -> None:
    """Persist one validated event and commit."""
    insert_transaction(conn, event)
    conn.commit()


def write_score_idempotent(conn: DbConnection, score: Mapping[str, object]) -> None:
    """Persist one score revision and commit."""
    insert_score(conn, score)
    conn.commit()
