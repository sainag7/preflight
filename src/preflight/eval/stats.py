"""Uncertainty for metric averages, treating the source document as the unit (D-004).

Why clusters and not queries: STELLA has a TCQ and a TAQ query for each passage, and some
documents supply several passages. If a system handles one of those well it usually
handles the others well, so they are not independent evidence. Resampling single queries
would pretend they are, giving intervals that are too narrow and p-values that are too
small. Resampling whole documents keeps related queries together.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray


def bootstrap_ci(
    values: ArrayLike,
    clusters: Sequence[str],
    n_resamples: int = 1000,
    seed: int = 0,
    level: float = 0.95,
) -> tuple[float, float]:
    """Percentile interval for the mean of `values`, resampling whole clusters.

    Clusters, not queries, are drawn because queries about one document are correlated
    (see the module docstring). Each resample draws as many clusters as there are, with
    replacement, and averages every query value in them, so a large document weighs more,
    just as it does in the reported mean.
    """
    if not 0 < level < 1:
        raise ValueError("level must be between 0 and 1")
    if n_resamples < 1:
        raise ValueError("n_resamples must be at least 1")
    sums, counts = _cluster_totals(values, clusters)
    n = len(sums)
    if n < 2:
        # Every resample would be identical: a zero-width interval, which reads as certainty.
        raise ValueError("an interval needs at least two clusters")
    # Per-cluster totals are enough to rebuild any resample's mean, so no Python loop.
    drawn = np.random.default_rng(seed).integers(n, size=(n_resamples, n))
    means = sums[drawn].sum(axis=1) / counts[drawn].sum(axis=1)
    low, high = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return float(low), float(high)


def paired_permutation_test(
    a: ArrayLike,
    b: ArrayLike,
    clusters: Sequence[str],
    n_permutations: int = 10_000,
    seed: int = 0,
) -> float:
    """Two-sided p-value for "systems a and b do equally well on average".

    `a[i]` and `b[i]` are the two systems' values for the same query. If the systems were
    equivalent, swapping their labels would not matter, so each permutation tosses a coin per
    document and, on heads, swaps them (flips the sign of the difference). A document's
    queries are swapped together, because they are correlated.

    The +1 counts the real labelling as one of the permutations. Without it p could be 0,
    which a finite number of random draws can never show.
    """
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if x.shape != y.shape:
        raise ValueError("a and b must score the same queries in the same order")
    if n_permutations < 1:
        raise ValueError("n_permutations must be at least 1")
    # The number of queries never changes, so comparing sums is comparing means.
    diffs, _ = _cluster_totals(x - y, clusters)
    flips = np.random.default_rng(seed).integers(
        2, size=(n_permutations, len(diffs)), dtype=np.int8
    )
    observed = diffs.sum()
    permuted = observed - 2 * (flips @ diffs)
    # Permutations that equal the observed value must count, despite rounding error.
    tolerance = 1e-9 * np.abs(diffs).sum()
    extreme = int((np.abs(permuted) >= abs(observed) - tolerance).sum())
    return (extreme + 1) / (n_permutations + 1)


def wilson(right: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a share of independent yes/no results.

    Not a bootstrap: with 13 results and none wrong, every resample would also have none wrong, and
    the interval would have no width.
    """
    if not 0 <= right <= n or n < 1:
        raise ValueError(f"can't take a share of {right} out of {n}")
    p, extra = right / n, z * z / n
    middle = (p + extra / 2) / (1 + extra)
    half = z * math.sqrt(p * (1 - p) / n + extra / (4 * n)) / (1 + extra)
    return max(0.0, middle - half), min(1.0, middle + half)


def cohen_kappa(pairs: Sequence[tuple[bool, bool]]) -> float | None:
    """How far two rounds of yes/no labels agree beyond chance: 1 is always, 0 is no better.

    Chance is what two rounds would share if each kept its own number of passes but handed them out
    at random. None if both rounds gave every result the same label, when chance explains it all.
    """
    if not pairs:
        raise ValueError("no labels to compare")
    n = len(pairs)
    agreed = sum(a == b for a, b in pairs)
    first, second = sum(a for a, _ in pairs), sum(b for _, b in pairs)
    chance = first * second + (n - first) * (n - second)
    return None if chance == n * n else (agreed * n - chance) / (n * n - chance)


def _cluster_totals(
    values: ArrayLike, clusters: Sequence[str]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Sum and number of values per cluster, in sorted cluster order."""
    v = np.asarray(values, dtype=float)
    if v.ndim != 1 or len(v) != len(clusters) or not len(v):
        raise ValueError("values and clusters must be non-empty and the same length")
    # One NaN would turn the whole interval into NaN, or a p-value into nonsense.
    if not np.isfinite(v).all():
        raise ValueError("values must be finite")
    names, index = np.unique(np.asarray(clusters, dtype=str), return_inverse=True)
    sums = np.bincount(index, weights=v, minlength=len(names))
    return sums, np.bincount(index, minlength=len(names)).astype(float)
