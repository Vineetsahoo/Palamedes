"""A package for an auditor: only the auditor can open it, and changes show."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "cryptography.hazmat.primitives.hpke",
    reason="locking needs the optional 'sign' packages",
    exc_type=ImportError,
)

from palamedes.envelope import load_reader, lock, new_reader, unlock

TEXT = b'{"from_account": "A-1029", "to_account": "A-7741"}'


def test_only_the_named_reader_can_open_it() -> None:
    auditor, stranger = new_reader(), new_reader()
    package = lock(TEXT, auditor.public, "incident-1")
    assert unlock(package, auditor, "incident-1") == TEXT
    assert b"A-1029" not in str(package).encode()
    with pytest.raises(ValueError, match="cannot be opened"):
        unlock(package, stranger, "incident-1")


def test_a_changed_or_renamed_package_does_not_open() -> None:
    auditor = new_reader()
    package = lock(TEXT, auditor.public, "incident-1")
    with pytest.raises(ValueError, match="cannot be opened"):
        unlock(package, auditor, "incident-2")
    last = package["locked"][-1]
    changed = {**package, "locked": package["locked"][:-1] + ("0" if last != "0" else "1")}
    with pytest.raises(ValueError, match="cannot be opened"):
        unlock(changed, auditor, "incident-1")
    for odd in ({}, {**package, "method": "none"}, {**package, "locked": "zz"}):
        with pytest.raises(ValueError, match="cannot be opened"):
            unlock(odd, auditor, "incident-1")


def test_reader_keys_survive_a_file(tmp_path: Path) -> None:
    auditor = new_reader()
    auditor.save(tmp_path / "auditor.key")
    assert (tmp_path / "auditor.key").stat().st_mode & 0o077 == 0
    package = lock(TEXT, auditor.public, "incident-1")
    assert unlock(package, load_reader(tmp_path / "auditor.key"), "incident-1") == TEXT
    with pytest.raises(FileExistsError):
        auditor.save(tmp_path / "auditor.key")
