"""SAMM drift detection (JSD over moving windows, rolling limit, hold rule, seasonal ref)."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal


def make_edges(val_scores: Sequence[float]) -> tuple[float, ...]:
    """Compute quantile bin edges from validation scores with extra tail resolution."""
    if not val_scores:
        return (0.05, 0.25, 0.5, 0.75, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999)
    sorted_scores = sorted(val_scores)
    n = len(sorted_scores)
    quantiles = [i / 19 * 0.95 for i in range(20)] + [0.98, 0.99, 0.995, 0.999]
    edges: list[float] = []
    for q in quantiles:
        pos = q * (n - 1)
        lo = math.floor(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        val = sorted_scores[lo] * (1.0 - frac) + sorted_scores[hi] * frac
        if not edges or val > edges[-1]:
            edges.append(val)
    return tuple(edges[1:])


def jsd(p_counts: Sequence[float], q_counts: Sequence[float]) -> float:
    """Jensen-Shannon divergence between two histograms: 0 = identical, ln(2) = disjoint."""
    if len(p_counts) != len(q_counts):
        raise ValueError("Histograms must have equal length")
    p_sum = float(sum(p_counts))
    q_sum = float(sum(q_counts))
    if p_sum <= 0.0 or q_sum <= 0.0:
        return 0.0

    kl_p = 0.0
    kl_q = 0.0
    for pc, qc in zip(p_counts, q_counts, strict=True):
        p_i = pc / p_sum
        q_i = qc / q_sum
        m_i = 0.5 * (p_i + q_i)
        if p_i > 0.0 and m_i > 0.0:
            kl_p += p_i * math.log(p_i / m_i)
        if q_i > 0.0 and m_i > 0.0:
            kl_q += q_i * math.log(q_i / m_i)
    return 0.5 * (kl_p + kl_q)


def _bin_index(edges: Sequence[float], score: float) -> int:
    lo = 0
    hi = len(edges)
    while lo < hi:
        mid = (lo + hi) // 2
        if edges[mid] <= score:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


@dataclass(frozen=True)
class DriftReading:
    """Single emission from ScoreDrift when check interval is reached."""

    signal: float
    threshold: float | None
    alarm: bool


@dataclass(frozen=True)
class DriftSnapshot:
    """Serializable state snapshot for restarting detector without losing history."""

    edges: tuple[float, ...]
    n_t: int
    n_r: int
    pct: float
    history: int
    every: int
    hold: int
    warmup: int
    t_bins: tuple[int, ...]
    r_bins: tuple[int, ...]
    past: tuple[float, ...]
    seen: int
    above: int
    threshold_mode: Literal["percentile", "spear"] = "percentile"
    spear_limit: float | None = None


class ScoreDrift:
    """SAMM-style label-free score distribution drift detector.

    Supports both rolling empirical percentile ('percentile', default) and
    SAMM's SPEAR streaming quantile estimator ('spear', PLAN.md section 14.1).
    """

    def __init__(
        self,
        edges: Sequence[float],
        n_t: int,
        n_r: int,
        pct: float = 95.0,
        history: int = 2000,
        every: int = 200,
        hold: int = 5,
        warmup: int = 100,
        threshold_mode: Literal["percentile", "spear"] = "percentile",
        spear_eta: float = 0.05,
    ) -> None:
        if n_t <= 0 or n_r <= 0 or every <= 0 or hold <= 0:
            raise ValueError("Window sizes, check frequency and hold must be positive")
        if threshold_mode not in ("percentile", "spear"):
            raise ValueError(f"Unsupported threshold_mode: {threshold_mode}")
        self.edges = tuple(edges)
        self.n_t = n_t
        self.n_r = n_r
        self.pct = pct
        self.history = history
        self.every = every
        self.hold = hold
        self.warmup = warmup
        self.threshold_mode: Literal["percentile", "spear"] = threshold_mode
        self.spear_eta = spear_eta

        num_bins = len(self.edges) + 1
        self.t: deque[int] = deque()
        self.r: deque[int] = deque()
        self.ct: list[int] = [0] * num_bins
        self.cr: list[int] = [0] * num_bins
        self.past: deque[float] = deque(maxlen=history)
        self.spear_limit: float | None = None
        self.seen = 0
        self.above = 0

    def reset_for_release(self) -> None:
        """Reset learned threshold history after an intentional model or pattern release."""
        self.past.clear()
        self.spear_limit = None
        self.above = 0

    def _current_limit(self) -> float:
        if self.threshold_mode == "spear":
            if self.spear_limit is None:
                self.spear_limit = _percentile(list(self.past), self.pct)
            return self.spear_limit
        return _percentile(list(self.past), self.pct)

    def _update_spear_quantile(self, signal: float) -> None:
        if self.spear_limit is None:
            self.spear_limit = _percentile(list(self.past), self.pct)
        q = self.pct / 100.0
        scale = max(self.spear_limit, 1e-4)
        step = self.spear_eta * scale * (q if signal > self.spear_limit else (q - 1.0))
        self.spear_limit = max(1e-6, self.spear_limit + step)

    def update(self, score: float) -> DriftReading | None:
        """Feed one score; returns DriftReading every `every` events once filled."""
        b = _bin_index(self.edges, score)
        self.t.append(b)
        self.ct[b] += 1
        if len(self.t) > self.n_t:
            old = self.t.popleft()
            self.ct[old] -= 1
            self.r.append(old)
            self.cr[old] += 1
        if len(self.r) > self.n_r:
            evicted = self.r.popleft()
            self.cr[evicted] -= 1

        self.seen += 1
        if len(self.r) < self.n_r or self.seen % self.every != 0:
            return None

        signal = jsd(self.ct, self.cr)
        if len(self.past) < self.warmup:
            self.past.append(signal)
            if len(self.past) == self.warmup and self.threshold_mode == "spear":
                self.spear_limit = _percentile(list(self.past), self.pct)
            return DriftReading(signal=signal, threshold=None, alarm=False)

        limit = self._current_limit()
        self.above = self.above + 1 if signal > limit else 0
        if self.above == 0:
            self.past.append(signal)
            if self.threshold_mode == "spear":
                self._update_spear_quantile(signal)
        return DriftReading(signal=signal, threshold=limit, alarm=self.above >= self.hold)

    def current_jsd(self) -> float | None:
        """Return JSD between current target and reference histograms if both are non-empty."""
        if not self.t or not self.r:
            return None
        return jsd(self.ct, self.cr)

    def snapshot(self) -> DriftSnapshot:
        """Export deterministic state for persistence across restarts."""
        return DriftSnapshot(
            edges=self.edges,
            n_t=self.n_t,
            n_r=self.n_r,
            pct=self.pct,
            history=self.history,
            every=self.every,
            hold=self.hold,
            warmup=self.warmup,
            t_bins=tuple(self.t),
            r_bins=tuple(self.r),
            past=tuple(self.past),
            seen=self.seen,
            above=self.above,
            threshold_mode=self.threshold_mode,
            spear_limit=self.spear_limit,
        )

    @classmethod
    def from_snapshot(cls, snap: DriftSnapshot) -> ScoreDrift:
        """Restore detector from a previously saved snapshot."""
        inst = cls(
            edges=snap.edges,
            n_t=snap.n_t,
            n_r=snap.n_r,
            pct=snap.pct,
            history=snap.history,
            every=snap.every,
            hold=snap.hold,
            warmup=snap.warmup,
            threshold_mode=snap.threshold_mode,
        )
        for b in snap.t_bins:
            inst.t.append(b)
            inst.ct[b] += 1
        for b in snap.r_bins:
            inst.r.append(b)
            inst.cr[b] += 1
        inst.past.extend(snap.past)
        inst.spear_limit = snap.spear_limit
        inst.seen = snap.seen
        inst.above = snap.above
        return inst


def categorical_mix_jsd(
    target_pairs: Iterable[tuple[str, str]],
    reference_pairs: Iterable[tuple[str, str]],
) -> float | None:
    """Compute JSD between payment (pay_format, pay_currency) distributions."""
    t_counts: dict[tuple[str, str], int] = {}
    r_counts: dict[tuple[str, str], int] = {}
    for pair in target_pairs:
        t_counts[pair] = t_counts.get(pair, 0) + 1
    for pair in reference_pairs:
        r_counts[pair] = r_counts.get(pair, 0) + 1

    if not t_counts or not r_counts:
        return None
    vocab = sorted(set(t_counts.keys()) | set(r_counts.keys()))
    p = [float(t_counts.get(k, 0)) for k in vocab]
    q = [float(r_counts.get(k, 0)) for k in vocab]
    return jsd(p, q)


def seasonal_baseline_ratio(
    current_value: float,
    same_hour_prior_days: Sequence[float],
) -> float | None:
    """Compare current window metric with median of the same hour on earlier days."""
    if not same_hour_prior_days:
        return None
    baseline = _percentile(same_hour_prior_days, 50.0)
    if baseline <= 0.0:
        return None
    return current_value / baseline
