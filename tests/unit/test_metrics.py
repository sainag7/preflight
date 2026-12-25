"""Hand-worked cases, then a cross-check against trec_eval, the standard scorer."""

from __future__ import annotations

import math
import random

import pytest
import pytrec_eval

from preflight.eval.metrics import mrr_at_k, ndcg_at_k, recall_at_k

LETTERS = list("abcdefghijklmnop")


@pytest.mark.parametrize("rank", [1, 2, 5, 10])
def test_one_relevant_passage(rank: int):
    relevant = {LETTERS[rank - 1]: 1}
    assert ndcg_at_k(LETTERS, relevant, 10) == pytest.approx(1 / math.log2(rank + 1))
    assert mrr_at_k(LETTERS, relevant, 10) == 1 / rank
    assert recall_at_k(LETTERS, relevant, 10) == 1


def test_the_cutoff_is_inclusive_at_k_and_nothing_counts_after_it():
    relevant = {LETTERS[10]: 1}
    for metric in (ndcg_at_k, mrr_at_k, recall_at_k):
        assert metric(LETTERS, relevant, 10) == 0
        assert metric(LETTERS, relevant, 11) > 0
        assert metric([], relevant, 10) == 0


def test_graded_gain_is_linear_not_exponential():
    # Exponential gain (2^3 - 1 = 7) would give a different number.
    expected = (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
    assert ndcg_at_k(["a", "b"], {"a": 1, "b": 3, "c": 0}, 10) == pytest.approx(expected)


def test_undefined_or_inflated_scores_are_refused():
    for metric in (ndcg_at_k, mrr_at_k, recall_at_k):
        with pytest.raises(ValueError, match="twice"):
            metric(["a", "a"], {"a": 1}, 10)
        with pytest.raises(ValueError, match="no relevant"):
            metric(["a"], {"a": 0}, 10)
        with pytest.raises(ValueError, match="k must"):
            metric(["a"], {"a": 1}, 0)


def trec_eval(run: dict[str, dict[str, float]], qrels: dict[str, dict[str, int]], *names: str):
    return pytrec_eval.RelevanceEvaluator(qrels, set(names)).evaluate(run)


def test_metrics_agree_with_trec_eval_on_random_rankings():
    rng = random.Random(0)
    pool = [f"p{i:03}" for i in range(150)]
    rankings: dict[str, list[str]] = {}
    qrels: dict[str, dict[str, int]] = {}
    for n in range(300):
        rankings[f"q{n}"] = rng.sample(pool, rng.randint(1, 130))
        # A third have one relevant passage, as in STELLA; the rest are graded.
        judged = rng.sample(pool, 1 if n % 3 == 0 else rng.randint(2, 30))
        qrels[f"q{n}"] = {p: rng.randint(0, 3) for p in judged} | {judged[0]: rng.randint(1, 3)}

    # trec_eval ignores list order: it sorts by score and breaks ties by passage ID,
    # descending. Our order is already final, so we hand it scores made from the rank.
    # They are distinct, which leaves it no tie to break.
    run = {q: {p: float(-r) for r, p in enumerate(ids)} for q, ids in rankings.items()}
    scored = trec_eval(run, qrels, "ndcg_cut.10", "recall.10,100")
    # recip_rank has no cutoff, so cut the run instead.
    top_10 = {q: {p: float(-r) for r, p in enumerate(ids[:10])} for q, ids in rankings.items()}
    reciprocal = trec_eval(top_10, qrels, "recip_rank")

    assert len(scored) == 300
    for q, ids in rankings.items():
        assert ndcg_at_k(ids, qrels[q], 10) == pytest.approx(scored[q]["ndcg_cut_10"])
        assert recall_at_k(ids, qrels[q], 10) == pytest.approx(scored[q]["recall_10"])
        assert recall_at_k(ids, qrels[q], 100) == pytest.approx(scored[q]["recall_100"])
        assert mrr_at_k(ids, qrels[q], 10) == pytest.approx(reciprocal[q]["recip_rank"])


def test_tied_scores_are_why_rank_must_be_passed():
    # The ranking contract breaks ties by ascending ID, so "a" is first.
    ranked, relevant = ["a", "b", "c"], {"a": 1}
    tied = trec_eval({"q": dict.fromkeys(ranked, 1.0)}, {"q": relevant}, "ndcg_cut.10")
    by_rank = trec_eval({"q": {"a": 0.0, "b": -1.0, "c": -2.0}}, {"q": relevant}, "ndcg_cut.10")
    assert ndcg_at_k(ranked, relevant, 10) == by_rank["q"]["ndcg_cut_10"] == 1
    assert tied["q"]["ndcg_cut_10"] == pytest.approx(0.5)
