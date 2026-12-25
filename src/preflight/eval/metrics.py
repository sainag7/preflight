"""Ranking metrics, scored by position in the list.

We score positions, not scores, because the pipeline already fixed the order (ties by
passage_id). trec_eval re-sorts by score and breaks ties its own way, so it would grade a
different ranking from the one a user sees. `relevant` maps passage ID to relevance
grade; a grade of 0 means judged and not relevant.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def ndcg_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, int], k: int) -> float:
    """Gain is the grade itself, divided by log2(rank + 1), as in trec_eval's ndcg_cut.

    Some libraries use 2^grade - 1 instead. For STELLA, with one passage of grade 1, both
    reduce to 1 / log2(rank + 1).
    """
    gains = [max(relevant.get(p, 0), 0) for p in _top(ranked_ids, k)]
    ideal = sorted(_positive(relevant).values(), reverse=True)[:k]
    return _dcg(gains) / _dcg(ideal)


def recall_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, int], k: int) -> float:
    """Share of all relevant passages found in the top k."""
    positive = _positive(relevant)
    return sum(p in positive for p in _top(ranked_ids, k)) / len(positive)


def mrr_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, int], k: int) -> float:
    """1 / rank of the first relevant passage, or 0 if it is below k."""
    positive = _positive(relevant)
    for rank, p in enumerate(_top(ranked_ids, k), start=1):
        if p in positive:
            return 1 / rank
    return 0.0


def _dcg(gains: Sequence[int]) -> float:
    return sum(g / math.log2(rank + 1) for rank, g in enumerate(gains, start=1))


def _top(ranked_ids: Sequence[str], k: int) -> Sequence[str]:
    if k < 1:
        raise ValueError("k must be at least 1")
    top = ranked_ids[:k]
    # A repeated relevant passage would be counted twice and push nDCG above 1.
    if len(set(top)) != len(top):
        raise ValueError("the ranking contains a passage twice")
    return top


def _positive(relevant: Mapping[str, int]) -> dict[str, int]:
    positive = {p: grade for p, grade in relevant.items() if grade > 0}
    # Returning 0 would blame the system for a gap in the labels.
    if not positive:
        raise ValueError("no relevant passage: the metric is undefined")
    return positive
