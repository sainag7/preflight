"""The diagnostic copy of rank_bm25's formula, checked against a slow literal version."""

from __future__ import annotations

import math
import random

import pytest

from scripts.diagnose.okapi import EPSILON, K1, B, top_k


def _literal(corpus: list[list[str]], query: list[str]) -> list[float]:
    """BM25Okapi as its source reads, one passage and one word at a time."""
    n, average = len(corpus), sum(map(len, corpus)) / len(corpus)
    idf = {}
    for word in {w for doc in corpus for w in doc}:
        df = sum(word in doc for doc in corpus)
        idf[word] = math.log(n - df + 0.5) - math.log(df + 0.5)
    floor = EPSILON * sum(idf.values()) / len(idf)
    idf = {w: v if v >= 0 else floor for w, v in idf.items()}
    return [
        sum(
            idf.get(w, 0)
            * doc.count(w)
            * (K1 + 1)
            / (doc.count(w) + K1 * (1 - B + B * len(doc) / average))
            for w in query
        )
        for doc in corpus
    ]


def test_matches_the_literal_formula_including_very_common_words():
    rng = random.Random(0)
    words = [f"w{i}" for i in range(60)]
    corpus = [["the"] * rng.randint(1, 3) + rng.choices(words, k=12) for _ in range(40)]
    query = ["the", "w1", "w2", "w2", "unseen"]
    expected = _literal(corpus, query)
    texts = [(f"p{i:02d}", " ".join(doc)) for i, doc in enumerate(corpus)]
    (found,) = top_k(texts, [" ".join(query)], str.split, 40)
    # "the" is in every passage, so every passage scores above zero.
    assert dict(found) == pytest.approx({f"p{i:02d}": s for i, s in enumerate(expected)})
    assert found == sorted(found, key=lambda hit: (-hit[1], hit[0]))
    assert top_k(texts, [" ".join(query)], str.split, 7)[0] == found[:7]


def test_without_the_quirk_a_word_in_every_passage_counts_for_nothing():
    texts = [("a", "the fin"), ("b", "the motor"), ("c", "the bay"), ("d", "the nose")]
    assert len(top_k(texts, ["the"], str.split, 4)[0]) == 4
    assert top_k(texts, ["the"], str.split, 4, epsilon=0)[0] == []
