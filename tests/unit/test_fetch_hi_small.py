"""Unpacking and checking the download, without the internet."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from scripts.fetch_hi_small import check, unpack


def test_a_zipped_and_a_plain_download_give_the_same_file(tmp_path: Path) -> None:
    zipped, plain = tmp_path / "a.part", tmp_path / "b.part"
    with zipfile.ZipFile(zipped, "w") as archive:
        archive.writestr("HI-Small_Trans.csv", "x,y\n")
    plain.write_text("x,y\n", encoding="utf-8")
    for number, download in enumerate((zipped, plain)):
        folder = tmp_path / str(number)
        folder.mkdir()
        unpack(download, folder / "HI-Small_Trans.csv")
        assert (folder / "HI-Small_Trans.csv").read_bytes() == b"x,y\n"
        assert not download.exists()


def test_a_zip_without_the_file_is_refused(tmp_path: Path) -> None:
    download = tmp_path / "a.part"
    with zipfile.ZipFile(download, "w") as archive:
        archive.writestr("other.csv", "x")
    with pytest.raises(ValueError, match="Expected"):
        unpack(download, tmp_path / "HI-Small_Trans.csv")


def test_a_changed_file_is_removed(tmp_path: Path) -> None:
    target = tmp_path / "f.csv"
    target.write_bytes(b"data")
    assert check(target, hashlib.sha256(b"data").hexdigest())
    with pytest.raises(ValueError, match="not the expected file"):
        check(target, "0" * 64)
    assert not target.exists()
