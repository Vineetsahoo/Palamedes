"""The services together: a bad release during an attack, from the release to the corrected scores.

PostgreSQL is real and Kafka is replaced. The same situation runs with real containers in the
workflow live-repair.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip(
    "cryptography.hazmat.primitives.asymmetric.mldsa", exc_type=ImportError, reason="sign"
)

from live.threads import ThreadSystem, postgres_binaries

pytestmark = pytest.mark.skipif(postgres_binaries() is None, reason="needs PostgreSQL programs")


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from evaluation.train import train_and_save_model

    folder = tmp_path_factory.mktemp("models")
    train_and_save_model(folder)
    return folder


@pytest.fixture(scope="module")
def finished(models: Path) -> Iterator[tuple[ThreadSystem, dict[str, Any]]]:
    from live.scenario import Situation

    system = ThreadSystem(models)
    try:
        yield system, Situation(system, "bad_release_during_attack", 101, rate=400).run().as_dict()
    finally:
        system.stop()


def test_it_is_found_rolled_back_by_two_people_and_corrected(
    finished: tuple[ThreadSystem, dict[str, Any]],
) -> None:
    _, result = finished
    assert [name for name, good in result["checks"].items() if not good] == []
    assert "a_changed_record_is_noticed" in result["checks"]
    assert result["numbers"]["scores_corrected"] > 0


def test_the_console_shows_every_step_and_the_changed_record(
    finished: tuple[ThreadSystem, dict[str, Any]],
) -> None:
    from fastapi.testclient import TestClient

    from console.app import create_app

    system, _ = finished
    ((incident_id,),) = system.rows(
        "SELECT incident_id::text FROM ops.repairs WHERE outcome = 'recovered'"
    )
    os.environ["DATABASE_URL"] = system.postgres.url
    with TestClient(create_app(Path(system.home)), base_url="http://127.0.0.1") as client:
        page = client.get(f"/incidents/{incident_id}").text
    assert page.count('class="is-done"') == 5
    assert "scores corrected" in page
    # The situation ends with someone rewriting a record.
    assert "CHANGED RECORDS" in page


def test_an_auditor_opens_the_package_and_sees_that_a_record_was_changed(
    finished: tuple[ThreadSystem, dict[str, Any]], tmp_path: Path
) -> None:
    import psycopg

    from palamedes.envelope import lock, new_reader
    from palamedes.seal import canonical, new_keys, sign_content
    from scripts.evidence_package import collect, open_package

    system, _ = finished
    ((incident_id,),) = system.rows("SELECT incident_id::text FROM ops.repairs LIMIT 1")
    with psycopg.connect(system.postgres.url) as conn:
        content = collect(conn, incident_id)
    assert content["alerts"] and content["records"]
    auditor, sender = new_reader(), new_keys()
    auditor.save(tmp_path / "auditor.key")
    sender.public.save(tmp_path / "people/sender.json")

    def _open(signed: dict[str, Any], about: str = incident_id) -> dict[str, Any]:
        package = lock(canonical(signed), auditor.public, f"incident/{about}")
        assert content["alerts"][0]["from_account"] not in json.dumps(package)
        return open_package(
            package, tmp_path / "auditor.key", system.seal_public, tmp_path / "people"
        )

    with pytest.raises(SystemExit, match="Do not trust this package: record"):
        _open(sign_content(content, sender))
    good = {**content, "records": content["records"][:1]}  # the untouched start of the chain
    assert _open(sign_content(good, sender)) == good
    with pytest.raises(SystemExit, match="no known person"):
        _open(sign_content(good, new_keys()))
    with pytest.raises(SystemExit, match="no known person"):  # alerts left out after signing
        _open({**sign_content(good, sender), "content": {**good, "alerts": []}})
    with pytest.raises(SystemExit, match="another incident"):
        _open(sign_content(good, sender), about="other")
