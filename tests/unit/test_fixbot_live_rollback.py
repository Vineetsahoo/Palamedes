"""The signed rollback must not depend on the settings file that the fix bot happens to have."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from services.common import JsonLogger
from services.fixbot.main import process_incident_for_fix
from services.fixbot.settings import FixbotSettings

INCIDENT = "0e5f8f4e-1111-4c1b-9a50-0123456789ab"
NOW = datetime(2027, 1, 1, tzinfo=UTC).isoformat()
RELEASE = {
    "release_id": "r2",
    "bad": {"model": "m1", "alert_limit": 0.001},
    "good": {"model": "m1", "alert_limit": 0.14},
}


class _Db:
    def __init__(self) -> None:
        self.stored: list[tuple[Any, ...]] = []

    def cursor(self) -> _Db:
        return self

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        if "INSERT INTO ops.repairs" in sql:
            self.stored.append(params)

    def fetchone(self) -> tuple[dict[str, Any]]:
        return (
            {
                "window_start": NOW,
                "window_end": NOW,
                "release_recent": 1,
                "release_growth": 9.0,
                "alerts_removed": 0.9,
            },
        )

    def commit(self) -> None:
        return None


@pytest.mark.parametrize("same_settings", [True, False])
def test_a_bad_release_always_gets_an_exact_rollback(
    same_settings: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "config").mkdir()
    older = "0.14" if same_settings else "null"
    (tmp_path / "config/scoring.yml").write_text(
        "active_model_version: m1\nrelease_id: r2\nprevious_model_version: m1\n"
        f"previous_alert_limit: {older}\nalert_limit: 0.001\n",
        encoding="utf-8",
    )
    db = _Db()
    settings = FixbotSettings(repo_root=tmp_path, fixbot_app_key="", github_repo="a/b")
    message = {"incident_id": INCIDENT, "verdict": "bad_release", "release": RELEASE}
    repair_id = process_incident_for_fix(db, message, settings, JsonLogger("fixbot"))

    assert repair_id is not None
    first, last = db.stored[0], db.stored[-1]
    assert first[3] is None  # the rollback is stored before anything that can fail
    for row in (first, last):
        assert (row[0], row[2]) == (repair_id, "H1")
        assert json.loads(row[6]) == {"incident_id": INCIDENT, **RELEASE}
    assert (last[3] is not None) is same_settings  # the pull request needs the right file
    assert ("no_pull_request" in capsys.readouterr().out) is not same_settings
