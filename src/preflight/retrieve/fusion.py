"""Merges ranked lists from different retrievers into one.

BM25 scores have no upper limit and cosine similarities stay below 1, so they can't simply
be added. The two methods here solve that differently:

- Reciprocal rank fusion ignores scores and uses positions only.
- Normalized averaging rescales each list to 0..1 first, so a clear winner keeps its lead.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from preflight.config import FusionConfig
from preflight.interfaces import Fuser, base_name
from preflight.schemas import Candidate


def rescale(scores: Sequence[float]) -> list[float]:
    """Stretch scores to 0..1, so that lists with different scales can be averaged."""
    if not scores:
        return []
    high, low = max(scores), min(scores)
    # NaN compares false with everything, so it would pass through and scramble the order.
    if not all(map(math.isfinite, scores)):
        raise ValueError("scores must be finite numbers")
    if high == low:
        # All equally good, not equally bad.
        return [1.0] * len(scores)
    return [(s - low) / (high - low) for s in scores]


class _WeightedFuser:
    """Shared part: a passage's score is the weighted sum of what each list gives it.

    A passage missing from a list gets 0 from it, which is also what the lowest-ranked
    passages get, so falling just outside a list costs almost nothing.
    """

    def __init__(self, weights: Mapping[str, float], *, rewrite_share: float | None = None) -> None:
        if rewrite_share is not None and not 0 <= rewrite_share <= 1:
            raise ValueError(f"rewrite_share must be between 0 and 1, got {rewrite_share}")
        self._rewrite_share = rewrite_share
        if not weights or min(weights.values()) < 0 or sum(weights.values()) <= 0:
            raise ValueError("weights must be non-negative and not all zero")
        total = sum(weights.values())
        self._weights = {name: w / total for name, w in weights.items()}

    def _points(self, candidates: Sequence[Candidate]) -> list[float]:
        raise NotImplementedError

    def fuse(self, lists: Mapping[str, list[Candidate]], k: int) -> list[Candidate]:
        # Rewritten queries add lists ("bm25@rw1") to their retriever's.
        if unknown := {base_name(name) for name in lists} ^ self._weights.keys():
            raise ValueError(f"lists and weights do not match: {sorted(unknown)}")
        totals: dict[str, float] = {}
        seen: dict[str, dict[str, float]] = {}
        # Sorted, because float addition depends on order and a result must not.
        for name in sorted(lists):
            weight = self._weight(name, lists)
            points = self._points(lists[name])
            for candidate, value in zip(lists[name], points, strict=True):
                pid = candidate.passage_id
                totals[pid] = totals.get(pid, 0.0) + weight * value
                seen.setdefault(pid, {})[name] = candidate.score
        # A list with weight 0 must not add passages, or it would still affect the result.
        ranked = sorted(((-s, pid) for pid, s in totals.items() if s > 0))[:k]
        return [
            Candidate(passage_id=pid, score=-s, stage_scores=seen[pid] | {"fusion": -s})
            for s, pid in ranked
        ]

    def _weight(self, name: str, lists: Mapping[str, list[Candidate]]) -> float:
        """The retriever's weight. With `rewrite_share` set, its rewritten queries together get
        that part of it and the original query gets the rest.
        """
        weight = self._weights[base_name(name)]
        siblings = [other for other in lists if base_name(other) == base_name(name)]
        rewrites = sum(other != base_name(other) for other in siblings)
        # A failed rewrite leaves only the original, which then counts in full.
        if self._rewrite_share is None or rewrites in (0, len(siblings)):
            return weight
        share = self._rewrite_share
        return weight * (share / rewrites if name != base_name(name) else 1 - share)


class RRFFuser(_WeightedFuser):
    """weight / (k + rank). A larger k makes the top ranks count for less.

    `k` has no default, so the config, and with it the manifest, always records it.
    """

    def __init__(
        self, weights: Mapping[str, float], *, k: int, rewrite_share: float | None = None
    ) -> None:
        super().__init__(weights, rewrite_share=rewrite_share)
        if k < 0:
            raise ValueError("k must not be negative")
        self._k = k

    def _points(self, candidates: Sequence[Candidate]) -> list[float]:
        return [1 / (self._k + rank) for rank in range(1, len(candidates) + 1)]


class NormalizedAverageFuser(_WeightedFuser):
    """weight x (score - lowest) / (highest - lowest), within each list."""

    def _points(self, candidates: Sequence[Candidate]) -> list[float]:
        return rescale([c.score for c in candidates])


def make_fuser(config: FusionConfig) -> Fuser:
    if config.method == "rrf":
        return RRFFuser(**config.params)
    if config.method == "normalized_avg":
        return NormalizedAverageFuser(**config.params)
    raise ValueError(f"unknown fusion method '{config.method}'")
