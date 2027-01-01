"""Second look: do the alerts that remain hang together through shared accounts, beyond chance?"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

AlertAccounts = tuple[str, str]

MIN_ALERTS = 5
DRAWS = 1000
QUANTILE = 0.99


@dataclass(frozen=True)
class SecondLook:
    """What is left after the alerts of a bad release are removed.

    `share_left` is the share of those alerts in the largest linked group, and `chance_limit` is
    the share that calm days reach by chance. `attack` is None when there is too little to tell. None never means "no attack".
    """

    alerts_left: int
    share_left: float | None
    chance_limit: float | None
    attack: bool | None


def count_alerts_touching_top_accounts(alerts: Sequence[AlertAccounts], top_n: int = 10) -> int:
    """Count alerts whose sender or receiver is one of the top_n most-alerted accounts."""
    per_account = Counter(account for pair in alerts for account in set(pair))
    top = {account for account, _ in per_account.most_common(top_n)}
    return sum(1 for pair in alerts if not top.isdisjoint(pair))


def account_share(alerts: Sequence[AlertAccounts], top_n: int = 10) -> float:
    """Share of alerts that touch the top_n accounts. An alert counts once."""
    if not alerts:
        return 0.0
    return count_alerts_touching_top_accounts(alerts, top_n) / len(alerts)


def _group_of_each(alerts: Sequence[AlertAccounts]) -> list[str]:
    """Name the group of every alert. Alerts that share accounts, directly or not, share a name."""
    parent: dict[str, str] = {}

    def root(account: str) -> str:
        parent.setdefault(account, account)
        while parent[account] != account:
            parent[account] = parent[parent[account]]
            account = parent[account]
        return account

    for sender, receiver in alerts:
        parent[root(sender)] = root(receiver)
    return [root(sender) for sender, _ in alerts]


def linked_alerts(alerts: Sequence[AlertAccounts]) -> int:
    """Size of the largest group of alerts that hang together through shared accounts.

    A hub paying many accounts forms one group, and so does a chain or a cycle. Unrelated
    alerts stay apart, however many there are.
    """
    return max(Counter(_group_of_each(alerts)).values(), default=0)


def linked_groups(alerts: Sequence[AlertAccounts], at_least: int = MIN_ALERTS) -> list[list[int]]:
    """Positions of the alerts in every linked group of this size. Two attacks are two groups."""
    groups: dict[str, list[int]] = {}
    for i, name in enumerate(_group_of_each(alerts)):
        groups.setdefault(name, []).append(i)
    return [group for group in groups.values() if len(group) >= at_least]


def linked_share(alerts: Sequence[AlertAccounts]) -> float:
    """Share of the alerts that belong to the largest linked group."""
    return linked_alerts(alerts) / len(alerts) if alerts else 0.0


def chance_limit(
    calm: Sequence[AlertAccounts],
    count: int,
    draws: int = DRAWS,
    quantile: float = QUANTILE,
    seed: int = 7,
) -> float:
    """The linked share that `count` alerts reach on calm days, at the given quantile.

    `calm` is in time order. Each draw takes alerts that followed each other, so that ordinary
    bursts, such as a shop paid many times in a row, count as ordinary.
    """
    if not 0 < count <= len(calm):
        raise ValueError("The chance limit needs a history at least as long as the count")
    rng = random.Random(seed)
    starts = (rng.randrange(len(calm) - count + 1) for _ in range(draws))
    shares = sorted(linked_share(calm[at : at + count]) for at in starts)
    return shares[min(draws - 1, math.ceil(quantile * draws) - 1)]


def second_look(
    kept: Sequence[AlertAccounts],
    calm: Sequence[AlertAccounts],
    seed: int = 7,
) -> SecondLook:
    """Check the alerts that the older version also raises against calm days."""
    left = len(kept)
    if left < MIN_ALERTS or left > len(calm):
        return SecondLook(left, None, None, None)
    limit = chance_limit(calm, left, seed=seed)
    if limit >= 1.0:  # calm days look just as linked, so nothing can stand out
        return SecondLook(left, None, None, None)
    share = linked_share(kept)
    return SecondLook(left, share, limit, share > limit)
