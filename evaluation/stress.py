"""Two ways to make linked alerts fail: busy honest accounts, and attackers who avoid sharing.

Both use the days that the final test already opened, so they are extra tests. They measure the
method and never change it. The rules are in docs/superpowers/specs/2026-12-31-extra-tests.md.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from evaluation.hidden_attack import MIN_FOUND, SHARE_LIMIT, wilson
from palamedes.concentration import MIN_ALERTS, AlertAccounts

if TYPE_CHECKING:
    from evaluation.network import History, Hour, Row

BUSY_SIZES = (2, 3, 5, 10, 20)  # honest alerts that share one busy account
BUSY_ACCOUNTS = 10  # the busiest accounts of the hour that are tried
GROUPS = (0, 10, 5, 3, 2, 1)  # payments that may share accounts. 0 means the attack stays whole
FLOOD = 50
UNUSUAL = 0.01


def busy_alerts(
    pairs: Sequence[AlertAccounts],
    alerts: NDArray[np.bool_],
    size: int,
    rng: np.random.Generator,
) -> list[NDArray[np.bool_]]:
    """For each of the busiest accounts, mark `size` of its ordinary payments as alerts."""
    free: dict[str, list[int]] = {}
    for i, pair in enumerate(pairs):
        if not alerts[i]:
            for account in set(pair):
                free.setdefault(account, []).append(i)
    counts = Counter({account: len(where) for account, where in free.items()})
    out = []
    for account, count in counts.most_common(BUSY_ACCOUNTS):
        if count >= size:
            mask = np.zeros(len(pairs), dtype=bool)
            mask[rng.choice(free[account], size=size, replace=False)] = True
            out.append(mask)
    return out


def split_attack(attack: Sequence[Row], group: int) -> list[Row]:
    """The same payments through new accounts, where only `group` payments in a row may share."""
    return [
        r._replace(
            from_account=f"{r.from_account}~{i // group if group else 0}",
            to_account=f"{r.to_account}~{i // group if group else 0}",
        )
        for i, r in enumerate(attack)
    ]


def answers(
    names: Sequence[AlertAccounts],
    alerts: NDArray[np.bool_],
    kept: NDArray[np.bool_],
    history: History,
) -> dict[str, Any]:
    """What the old rule, linked alerts alone and looking twice say about one hour."""
    seen = {
        part: [p for p, yes in zip(names, mask, strict=True) if yes]
        for part, mask in (("all", alerts), ("kept", kept))
    }

    def linked(part: str) -> bool:
        unusual = history.chance(seen[part])["linked_block"] <= UNUSUAL
        return unusual and len(seen[part]) >= MIN_ALERTS

    return {
        "n_all": len(seen["all"]),
        "n_kept": len(seen["kept"]),
        "linked_all": int(history.measures(seen["all"])["linked"]),
        "linked_kept": int(history.measures(seen["kept"])["linked"]),
        "says_today": history.measures(seen["all"])["share"] >= SHARE_LIMIT,
        "says_linked": linked("all"),
        "says_twice_linked": linked("kept"),
    }


def stress_hour(hour: Hour) -> list[dict[str, Any]]:
    """Every stress case in one hour, with the model and the limits of the main test."""
    normal = hour.scores >= hour.limit
    rng = np.random.default_rng([hour.seed, 3, int(hour.start.timestamp())])
    name = f"{hour.start:%d-%H}"
    table: list[dict[str, Any]] = []
    for size in BUSY_SIZES:
        for mask in busy_alerts(hour.pairs, normal, size, rng):
            # Either only the new version flags the busy account, or the older one does too.
            for who, kept in (("new_only", normal), ("both", normal | mask)):
                table.append(
                    {"case": "busy", "hour": name, "level": size, "who": who}
                    | answers(hour.pairs, normal | mask, kept, hour.history)
                )
    flood = hour.flood_limit(FLOOD)
    for pattern_id, kind, attack in hour.attacks:
        for group in GROUPS:
            moved = split_attack(attack, group)
            scores = hour.score_with(moved)
            names = [*hour.pairs, *((r.from_account, r.to_account) for r in moved)]
            alerts = scores >= hour.limit
            found = int(alerts[len(hour.pairs) :].sum())
            row = {
                "case": "evade", "hour": name, "level": group, "pattern": pattern_id,
                "kind": kind, "size": len(moved), "found": found,
            }  # fmt: skip
            if found >= MIN_FOUND and flood is not None:
                row |= answers(names, scores >= flood, alerts, hour.history)
            table.append(row)
    return table


METHODS = ("today", "linked", "twice_linked")


def summarise(table: pd.DataFrame) -> pd.DataFrame:
    """Busy accounts give wrong warnings. Evading attacks give reports, among those seen."""
    rows = []
    busy = table[table["case"] == "busy"]
    for (who, level), part in busy.groupby(["who", "level"]):
        for method in METHODS:
            hits = int(part[f"says_{method}"].astype(bool).sum())
            low, high = wilson(hits, len(part))
            rows.append(
                {
                    "case": f"busy_{who}", "level": level, "method": method, "tried": len(part),
                    "seen": len(part), "warned": hits / len(part), "low": low, "high": high,
                    "hours": part["hour"].nunique(), "patterns": 0,
                }
            )  # fmt: skip
    evade = table[table["case"] == "evade"]
    for level, part in evade.groupby("level"):
        seen = part[part["found"] >= MIN_FOUND]
        for method in METHODS:
            hits = int(seen[f"says_{method}"].astype(bool).sum())
            low, high = wilson(hits, len(seen))
            rows.append(
                {
                    "case": "evade", "level": level, "method": method, "tried": len(part),
                    "seen": len(seen), "warned": hits / len(seen) if len(seen) else float("nan"),
                    "low": low, "high": high,
                    "hours": seen["hour"].nunique(), "patterns": seen["pattern"].nunique(),
                }
            )  # fmt: skip
    return pd.DataFrame(rows)
