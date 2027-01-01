"""A person signs exactly what they saw, and nothing that changed meanwhile."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip(
    "cryptography.hazmat.primitives.asymmetric.mldsa", exc_type=ImportError, reason="sign"
)

from palamedes.rollback import Fix, Version
from palamedes.seal import new_keys
from scripts.approve_fix import sign

SEEN = Fix("inc-1", "r2", Version("m1", 0.001), Version("m1", 0.14))
SWAPPED = Fix("inc-1", "r2", Version("m1", 0.001), Version("m1", 0.99))


class _Db:
    def __init__(self, fix: Fix, passed: bool | None = True, fingerprint: str = "") -> None:
        self.row = (
            "r",
            fix.as_dict(),
            fingerprint or fix.fingerprint,
            passed,
            {},
            "bad_release",
            0,
        )
        self.signed: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _Db:
        if "INSERT" in sql:
            self.signed.append(params)
        return self

    def fetchone(self) -> tuple[Any, ...]:
        return self.row

    def commit(self) -> None:
        return None


@pytest.fixture(scope="module")
def key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("keys") / "a.key"
    new_keys().save(path)
    return path


def test_the_fix_that_was_shown_gets_signed(key: Path) -> None:
    db = _Db(SEEN)
    sign(db, "r", key, SEEN.fingerprint)
    assert db.signed[0][0] == SEEN.fingerprint


@pytest.mark.parametrize(
    "db",
    [
        _Db(SWAPPED),  # swapped after it was shown
        _Db(SWAPPED, fingerprint=SEEN.fingerprint),  # swapped, with the old fingerprint left
        _Db(SEEN, passed=False),
        _Db(SEEN, passed=None),
    ],
)
def test_anything_else_is_refused(db: _Db, key: Path) -> None:
    with pytest.raises(SystemExit):
        sign(db, "r", key, SEEN.fingerprint)
    assert db.signed == []
