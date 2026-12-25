"""Small, dependency-free statistics used across projects.

Everything here is exact or seeded so results are reproducible.

- wilson_interval: 95% interval for a single accuracy
- mcnemar_exact: paired test for two conditions scored on the same items
- holm: correct p-values when several comparisons are planned
- cluster_bootstrap_ci: interval that resamples whole groups (e.g. an incident and all its variants)
- mcnemar_power: chance of detecting a planned difference with n paired items
"""

from __future__ import annotations

import math
import random
from typing import Callable, Hashable, Sequence


def wilson_interval(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for k successes out of n."""
    if n <= 0:
        raise ValueError("n must be positive")
    if not 0 <= k <= n:
        raise ValueError("k must be between 0 and n")
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def _binom_cdf_half(k: int, n: int) -> float:
    """P(X <= k) for X ~ Binomial(n, 0.5)."""
    if k < 0:
        return 0.0
    k = min(k, n)
    return sum(math.comb(n, i) for i in range(k + 1)) / 2**n


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value.

    b = items right under A and wrong under B; c = the reverse.
    Items where both agree carry no information about the difference.
    """
    if b < 0 or c < 0:
        raise ValueError("counts must be non-negative")
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * _binom_cdf_half(min(b, c), n))


def mcnemar_from_pairs(correct_a: Sequence[bool], correct_b: Sequence[bool]) -> tuple[int, int, float]:
    """Return (b, c, p) from per-item correctness under two conditions."""
    if len(correct_a) != len(correct_b):
        raise ValueError("both conditions must be scored on the same items")
    b = sum(1 for x, y in zip(correct_a, correct_b) if x and not y)
    c = sum(1 for x, y in zip(correct_a, correct_b) if y and not x)
    return b, c, mcnemar_exact(b, c)


def holm(pvalues: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, returned in the input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def cluster_bootstrap_ci(
    values: Sequence[float],
    clusters: Sequence[Hashable],
    stat: Callable[[Sequence[float]], float] = lambda v: sum(v) / len(v),
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 388,
) -> tuple[float, float, float]:
    """Percentile bootstrap that resamples whole clusters.

    Use when items are not independent, e.g. the seven variants of one base
    incident. Returns (point_estimate, low, high).
    """
    if len(values) != len(clusters) or not values:
        raise ValueError("values and clusters must be the same non-zero length")
    groups: dict[Hashable, list[float]] = {}
    for v, g in zip(values, clusters):
        groups.setdefault(g, []).append(v)
    keys = list(groups)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        sample: list[float] = []
        for _ in keys:
            sample.extend(groups[keys[rng.randrange(len(keys))]])
        boots.append(stat(sample))
    boots.sort()
    lo = boots[int(math.floor((alpha / 2) * (n_boot - 1)))]
    hi = boots[int(math.ceil((1 - alpha / 2) * (n_boot - 1)))]
    return stat(list(values)), lo, hi


def mcnemar_power(n: int, p_b: float, p_c: float, alpha: float = 0.05) -> float:
    """Exact power of the two-sided McNemar test.

    n   : number of paired items
    p_b : chance an item is right under A only
    p_c : chance an item is right under B only
    The planned difference is p_b - p_c; the share of items that differ is p_b + p_c.
    """
    p_d = p_b + p_c
    if not 0 < p_d <= 1:
        raise ValueError("p_b + p_c must be in (0, 1]")
    q = p_b / p_d
    power = 0.0
    for d in range(1, n + 1):
        p_disc = math.comb(n, d) * p_d**d * (1 - p_d) ** (n - d)
        if p_disc < 1e-15:
            continue
        reject = sum(
            math.comb(d, k) * q**k * (1 - q) ** (d - k)
            for k in range(d + 1)
            if mcnemar_exact(k, d - k) < alpha
        )
        power += p_disc * reject
    return power


def binom_test_greater(k: int, n: int, p: float = 0.5) -> float:
    """Exact one-sided binomial test: P(X >= k) for X ~ Binomial(n, p)."""
    if not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n")
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))
