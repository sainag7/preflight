"""Cases whose answers are known without running the code."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from preflight.eval.stats import bootstrap_ci, cohen_kappa, paired_permutation_test


def ids(n: int) -> list[str]:
    return [f"d{i}" for i in range(n)]


def test_no_variation_gives_a_zero_width_interval():
    assert bootstrap_ci([0.5] * 20, ids(20)) == (0.5, 0.5)


def test_two_clusters_give_the_full_range():
    # Both draws hit the same cluster a quarter of the time each way, well beyond 2.5%.
    assert bootstrap_ci([0, 1], ["x", "y"]) == (0, 1)
    # At 40%, only the middle outcome (one of each) remains.
    assert bootstrap_ci([0, 1], ["x", "y"], level=0.4) == (0.5, 0.5)


def test_the_width_matches_theory():
    values = np.random.default_rng(1).normal(size=400)
    low, high = bootstrap_ci(values, ids(400), n_resamples=20_000)
    assert high - low == pytest.approx(2 * 1.96 * values.std() / 20, rel=0.05)
    assert low < values.mean() < high


def test_duplicating_queries_inside_clusters_adds_no_certainty():
    values = np.random.default_rng(2).random(50)
    interval = bootstrap_ci(values, ids(50))
    copied, clusters = np.tile(values, 4), ids(50) * 4
    assert bootstrap_ci(copied, clusters) == pytest.approx(interval)
    # The mistake this prevents: treating the copies as independent halves the width.
    low, high = bootstrap_ci(copied, ids(200))
    assert high - low < 0.65 * (interval[1] - interval[0])


def test_large_clusters_weigh_by_their_queries():
    # Resamples: x twice (0), y twice (1), or one of each (3 of 4 queries score 1).
    low, high = bootstrap_ci([0, 1, 1, 1], ["x", "y", "y", "y"], level=0.4)
    assert (low, high) == (0.75, 0.75)


def test_identical_systems_give_p_of_one():
    values = np.random.default_rng(3).random(30)
    assert paired_permutation_test(values, values, ids(30)) == 1.0


def test_an_obvious_difference_gives_the_smallest_possible_p_never_zero():
    # 40 documents all favour a. A permutation matches that with probability 2 / 2^40.
    assert paired_permutation_test([1] * 40, [0] * 40, ids(40)) == 1 / 10_001


def test_one_cluster_can_never_be_significant():
    # However many queries agree, it is one document: every flip is as extreme.
    assert paired_permutation_test([0.9] * 14, [0.1] * 14, ["x"] * 14) == 1.0


def test_p_matches_exact_enumeration():
    rng = np.random.default_rng(4)
    a, b = rng.random(16) + 0.2, rng.random(16)
    clusters = [f"d{i // 2}" for i in range(16)]
    diffs = (a - b).reshape(8, 2).sum(axis=1)
    sums = [np.dot(signs, diffs) for signs in itertools.product((1, -1), repeat=8)]
    exact = np.mean(np.abs(sums) >= abs(diffs.sum()) - 1e-12)
    p = paired_permutation_test(a, b, clusters, n_permutations=50_000)
    assert p == pytest.approx(exact, abs=0.01)
    assert paired_permutation_test(b, a, clusters, n_permutations=50_000) == p


def test_equal_sums_count_despite_rounding():
    # 0.1 is not exact in binary. With 3 documents, 2 of 8 sign patterns match the observed sum.
    p = paired_permutation_test([0.1, 0.1, 0.1], [0, 0, 0], ids(3), n_permutations=40_000)
    assert p == pytest.approx(0.25, abs=0.01)


def test_duplicated_queries_do_not_lower_p():
    rng = np.random.default_rng(5)
    a, b = rng.random(20) + 0.1, rng.random(20)
    p = paired_permutation_test(a, b, ids(20))
    assert paired_permutation_test(np.tile(a, 5), np.tile(b, 5), ids(20) * 5) == p
    assert paired_permutation_test(np.tile(a, 5), np.tile(b, 5), ids(100)) < p


def test_results_repeat_for_a_seed():
    values = np.random.default_rng(6).random(50)
    assert bootstrap_ci(values, ids(50)) == bootstrap_ci(values, ids(50))
    assert bootstrap_ci(values, ids(50), seed=1) != bootstrap_ci(values, ids(50))


def test_bad_input_is_refused():
    with pytest.raises(ValueError, match="two clusters"):
        bootstrap_ci([0.1, 0.9], ["x", "x"])
    with pytest.raises(ValueError, match="same length"):
        bootstrap_ci([0.1, 0.9], ["x"])
    with pytest.raises(ValueError, match="finite"):
        bootstrap_ci([0.1, float("nan")], ["x", "y"])
    with pytest.raises(ValueError, match="level"):
        bootstrap_ci([0.1, 0.9], ["x", "y"], level=95)
    with pytest.raises(ValueError, match="same queries"):
        paired_permutation_test([0.1, 0.9], [0.1], ["x", "y"])


def table(both: int, only_first: int, only_second: int, neither: int) -> list[tuple[bool, bool]]:
    cells = [(True, True)] * both + [(True, False)] * only_first
    return cells + [(False, True)] * only_second + [(False, False)] * neither


def test_kappa_by_hand():
    # They agree on 35 of 50. Chance gives 0.5 x 0.6 + 0.5 x 0.4 = 0.5, so (0.7 - 0.5) / 0.5.
    assert cohen_kappa(table(20, 5, 10, 15)) == pytest.approx(0.4)
    assert cohen_kappa(table(3, 0, 0, 4)) == 1
    assert cohen_kappa(table(0, 5, 5, 0)) == -1
    assert cohen_kappa(table(5, 5, 5, 5)) == 0


def test_kappa_says_nothing_when_every_label_is_the_same():
    """Agreeing on 10 passes out of 10 looks perfect, but there was nothing to tell apart."""
    assert cohen_kappa(table(10, 0, 0, 0)) is None
    with pytest.raises(ValueError, match="no labels"):
        cohen_kappa([])
