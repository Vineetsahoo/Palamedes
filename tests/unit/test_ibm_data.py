"""Reading HI-Small and cutting five banks, on a tiny file with the same shape."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from evaluation.five_banks import pick_banks, save_banks
from evaluation.ibm_data import (
    RAW_HEADER,
    frame_to_events,
    read_patterns,
    read_transactions,
)

ROW = "2022/09/01 00:20,{a},A1,{b},B1,10.50,US Dollar,11.00,Euro,Wire,{label}"


def write_csv(path: Path, rows: list[str], header: str = ",".join(RAW_HEADER)) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def test_rows_keep_their_values_and_accounts_carry_the_bank(tmp_path: Path) -> None:
    source = write_csv(tmp_path / "t.csv", [ROW.format(a="010", b="020", label=1)])
    frame = pd.concat(read_transactions(source))
    event = frame_to_events(frame)[0]
    assert event.from_account == "010:A1"
    assert str(event.amount_paid) == "11.00"
    assert event.pay_currency == "Euro"
    assert event.receiving_currency == "US Dollar"
    assert event.event_time.isoformat() == "2022-09-01T00:20:00+00:00"
    assert not hasattr(event, "label")


def test_a_changed_header_stops_the_run(tmp_path: Path) -> None:
    source = write_csv(tmp_path / "t.csv", [], header="Time,Bank")
    with pytest.raises(ValueError, match="Unexpected columns"):
        list(read_transactions(source))


def test_patterns_are_read_in_time_order(tmp_path: Path) -> None:
    path = tmp_path / "p.txt"
    path.write_text(
        "BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 2-degree Fan-Out\n"
        "2022/09/02 10:00,1,A,2,C,5,Euro,5,Euro,ACH,1\n"
        "2022/09/01 10:00,1,A,2,B,5,Euro,5,Euro,ACH,1\n"
        "END LAUNDERING ATTEMPT - FAN-OUT\n\n"
        "BEGIN LAUNDERING ATTEMPT - STACK\n"
        "2022/09/01 10:00,1,X,2,Y,5,Euro,5,Euro,ACH,1\n"
        "END LAUNDERING ATTEMPT - STACK\n",
        encoding="utf-8",
    )
    first, second = read_patterns(path)
    assert (first.kind, second.kind) == ("FAN-OUT", "STACK")
    assert [p.to_account for p in first.payments] == ["2:B", "2:C"]


def test_bank_choice_is_repeatable_and_widens_only_when_needed() -> None:
    seen = Counter({str(i): 100 + i for i in range(20)})
    bad = Counter({str(i): 30 for i in range(20)})
    first = pick_banks(seen, bad, size=(100, 130))
    assert first == pick_banks(seen, bad, size=(100, 130))
    assert first[1] == (100, 130)
    assert pick_banks(seen, bad, size=(118, 119))[1] == (59, 238)
    with pytest.raises(ValueError, match="Only 0 banks"):
        pick_banks(seen, Counter(), size=(100, 130))


def test_saved_banks_hold_both_sides_once(tmp_path: Path) -> None:
    rows = []
    for bank in "abcde":
        rows += [ROW.format(a=bank, b="z", label=1)] * 30
        rows += [ROW.format(a=bank, b=bank, label=0)] * 5
    source = write_csv(tmp_path / "t.csv", rows)
    note = save_banks(source, tmp_path / "out", expected_rows=len(rows))
    assert note["banks"]["a"] == {"payments": 35, "laundering": 30}  # type: ignore[index]
    with pytest.raises(ValueError, match="Stop and check"):
        save_banks(source, tmp_path / "out", expected_rows=1)
