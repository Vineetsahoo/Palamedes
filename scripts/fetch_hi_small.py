"""Download the two HI-Small files that IBM published on Kaggle, and check them.

python scripts/fetch_hi_small.py          # writes data/HI-Small_Trans.csv and ..._Patterns.txt

Public Kaggle datasets need no account. The data is IBM's, under CDLA-Sharing-1.0:
https://github.com/IBM/AML-Data. Read the licence first, and do not commit the files.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

SOURCE = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "ealtman2019/ibm-transactions-for-anti-money-laundering-aml/"
)
# Another project published this fingerprint of the full file on 23 September 2026:
# https://github.com/gaaprojects/AML_RLCD
TRANSACTIONS_SHA256 = "b19d39f515523373f991b689c07e11e7b0b95c17a2c27a87d91584ae16c5b040"
FILES: dict[str, str | None] = {
    "HI-Small_Trans.csv": TRANSACTIONS_SHA256,
    "HI-Small_Patterns.txt": None,
}


def unpack(download: Path, target: Path) -> None:
    """Kaggle sends some files as a zip with one member, and some as they are."""
    if not zipfile.is_zipfile(download):
        download.replace(target)
        return
    with zipfile.ZipFile(download) as archive:
        names = [n for n in archive.namelist() if Path(n).name == target.name]
        if len(names) != 1:
            raise ValueError(f"Expected {target.name} in the download, found {archive.namelist()}")
        with archive.open(names[0]) as inside, target.open("wb") as out:
            shutil.copyfileobj(inside, out)
    download.unlink()


def check(target: Path, expected: str | None) -> str:
    """Return the fingerprint. A different file is removed, so that nobody uses it by mistake."""
    with target.open("rb") as handle:
        found = hashlib.file_digest(handle, "sha256").hexdigest()
    if expected is not None and found != expected:
        target.unlink()
        raise ValueError(f"{target.name} is not the expected file: {found}")
    return found


def main() -> None:
    folder = Path("data")
    folder.mkdir(exist_ok=True)
    for name, expected in FILES.items():
        target = folder / name
        if not target.exists():
            part = folder / f"{name}.part"
            with (
                urllib.request.urlopen(SOURCE + name, timeout=120) as reply,
                part.open("wb") as out,
            ):
                shutil.copyfileobj(reply, out)
            unpack(part, target)
        print(name, check(target, expected))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"Download failed: {exc}")
