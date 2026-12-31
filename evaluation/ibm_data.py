"""Read IBM's public synthetic data: HI-Small (AMLworld) and the AMLSim practice sample.

The files stay in data/, which Git ignores. Download them by hand after reading the licence:
https://github.com/IBM/AML-Data (CDLA-Sharing-1.0) and https://github.com/IBM/AMLSim (Apache-2.0).
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pandas as pd

from palamedes.schema import TransactionEvent

HI_SMALL_ROWS = 5_078_345
TIME_FORMAT = "%Y/%m/%d %H:%M"
RAW_HEADER = (
    "Timestamp",
    "From Bank",
    "Account",
    "To Bank",
    "Account",
    "Amount Received",
    "Receiving Currency",
    "Amount Paid",
    "Payment Currency",
    "Payment Format",
    "Is Laundering",
)
COLUMNS = (
    "event_time",
    "from_bank",
    "from_account",
    "to_bank",
    "to_account",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "pay_currency",
    "pay_format",
    "label",
)
PATTERN_START = re.compile(r"^BEGIN LAUNDERING ATTEMPT - ([A-Z-]+)")


@dataclass(frozen=True)
class Pattern:
    """One laundering attempt from IBM's patterns file, in time order."""

    pattern_id: int
    kind: str
    payments: tuple[TransactionEvent, ...]

    @property
    def last_time(self) -> datetime:
        return self.payments[-1].event_time


def sha256_of(path: Path) -> str:
    """Fingerprint of a file, read in small parts."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def account_id(bank: str, account: str) -> str:
    """Bank and account together, because IBM's own code treats them as one account."""
    return f"{bank}:{account}"


def _event(number: int, row: dict[str, str] | pd.Series, when: datetime) -> TransactionEvent:
    return TransactionEvent(
        event_id=UUID(int=number),
        schema_version=1,
        event_time=when,
        from_bank=str(row["from_bank"]),
        from_account=str(row["from_account"]),
        to_bank=str(row["to_bank"]),
        to_account=str(row["to_account"]),
        amount_paid=Decimal(str(row["amount_paid"])),
        pay_currency=str(row["pay_currency"]),
        amount_received=Decimal(str(row["amount_received"])),
        receiving_currency=str(row["receiving_currency"]),
        pay_format=str(row["pay_format"]),
    )


def read_transactions(path: Path, chunk_rows: int = 500_000) -> Iterator[pd.DataFrame]:
    """Yield HI-Small in parts, so that the whole file is never in memory at once."""
    with path.open(encoding="utf-8", newline="") as handle:
        header = tuple(next(csv.reader(handle)))
    if header != RAW_HEADER:
        raise ValueError(f"Unexpected columns in {path.name}: {header}")
    for part in pd.read_csv(
        path, header=0, names=list(COLUMNS), dtype=str, chunksize=chunk_rows, engine="c"
    ):
        part["event_time"] = pd.to_datetime(part["event_time"], format=TIME_FORMAT, utc=True)
        part["from_account"] = part["from_bank"] + ":" + part["from_account"]
        part["to_account"] = part["to_bank"] + ":" + part["to_account"]
        part["label"] = part["label"].astype("int8")
        yield part


def frame_to_events(frame: pd.DataFrame, first_id: int = 1) -> list[TransactionEvent]:
    """Turn rows into events. The label is dropped on purpose."""
    columns = [c for c in COLUMNS if c != "label"]
    return [
        _event(first_id + i, dict(zip(columns, values, strict=True)), values[0].to_pydatetime())
        for i, values in enumerate(frame[columns].itertuples(index=False, name=None))
    ]


def read_patterns(path: Path) -> list[Pattern]:
    """Read the laundering attempts that IBM lists beside HI-Small."""
    patterns: list[Pattern] = []
    kind: str | None = None
    rows: list[TransactionEvent] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for line in handle:
            text = line.strip()
            if match := PATTERN_START.match(text):
                kind, rows = match[1].rstrip("-"), []
            elif text.startswith("END LAUNDERING ATTEMPT"):
                if kind is None:
                    raise ValueError("A pattern ends before it begins")
                if rows:
                    rows.sort(key=lambda ev: ev.event_time)
                    patterns.append(Pattern(len(patterns), kind, tuple(rows)))
                kind = None
            elif text and kind is not None:
                values = dict(zip(COLUMNS, next(csv.reader([text])), strict=True))
                values["from_account"] = account_id(values["from_bank"], values["from_account"])
                values["to_account"] = account_id(values["to_bank"], values["to_account"])
                when = datetime.strptime(values["event_time"], TIME_FORMAT).replace(tzinfo=UTC)
                rows.append(_event((len(patterns) + 1) * 1_000_000 + len(rows), values, when))
    return patterns


def read_amlsim(folder: Path) -> tuple[pd.DataFrame, set[str]]:
    """Read the AMLSim sample: payments, and the accounts it marks as laundering."""
    payments = pd.read_csv(folder / "transactions.csv", dtype=str)
    nodes = pd.read_csv(folder / "nodes.csv", dtype=str)
    return payments, set(nodes.loc[nodes["isFraud"] != "0", "nodeid"])
