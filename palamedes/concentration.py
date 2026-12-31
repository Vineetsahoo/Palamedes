"""Second look: are the alerts that remain focused on a few accounts, beyond chance?"""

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

    `attack` is None when there is too little to tell. None never means "no attack".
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


def chance_limit(
    calm: Sequence[AlertAccounts],
    count: int,
    top_n: int = 10,
    draws: int = DRAWS,
    quantile: float = QUANTILE,
    seed: int = 7,
) -> float:
    """The share that `count` alerts from calm hours reach by chance, at the given quantile."""
    if not calm or count <= 0:
        raise ValueError("The chance limit needs calm alerts and a positive count")
    rng = random.Random(seed)
    pool = list(calm)
    shares = sorted(
        account_share(
            rng.sample(pool, count) if count <= len(pool) else rng.choices(pool, k=count), top_n
        )
        for _ in range(draws)
    )
    return shares[min(draws - 1, math.ceil(quantile * draws) - 1)]


def second_look(
    kept: Sequence[AlertAccounts],
    calm: Sequence[AlertAccounts],
    seed: int = 7,
) -> SecondLook:
    """Check the alerts that the older version also raises against calm hours."""
    left = len(kept)
    if left < MIN_ALERTS or not calm:
        return SecondLook(left, None, None, None)
    limit = chance_limit(calm, left, seed=seed)
    if limit >= 1.0:  # even random alerts would reach 100%, so no share can stand out
        return SecondLook(left, None, None, None)
    share = account_share(kept)
    return SecondLook(left, share, limit, share > limit)


def linked_alerts(alerts: Sequence[AlertAccounts]) -> int:
    """Size of the largest group of alerts that hang together through shared accounts.

    A hub paying many accounts forms one group, and so does a chain or a cycle. Unrelated
    alerts stay apart, however many there are.
    """
    parent: dict[str, str] = {}

    def root(account: str) -> str:
        parent.setdefault(account, account)
        while parent[account] != account:
            parent[account] = parent[parent[account]]
            account = parent[account]
        return account

    for sender, receiver in alerts:
        parent[root(sender)] = root(receiver)
    groups = Counter(root(sender) for sender, _ in alerts)
    return max(groups.values(), default=0)
