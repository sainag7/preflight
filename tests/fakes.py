"""Small deterministic stand-ins for real stages, used only in tests."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from preflight.schemas import Candidate, Passage, Query


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def ranked(scores: Mapping[str, float], stage: str, k: int) -> list[Candidate]:
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        Candidate(passage_id=pid, score=s, stage_scores={stage: s}) for pid, s in ordered[:k] if s
    ]


class OverlapRetriever:
    """Scores a passage by how many distinct query words it contains."""

    def __init__(self, passages: Sequence[Passage]) -> None:
        self._docs = {p.passage_id: _tokens(p.text) for p in passages}
        self.seen: list[Query] = []

    def search(self, query: Query, k: int) -> list[Candidate]:
        self.seen.append(query)
        words = _tokens(query.text)
        return ranked({pid: float(len(words & d)) for pid, d in self._docs.items()}, "overlap", k)

    def search_batch(self, queries: Sequence[Query], k: int) -> list[list[Candidate]]:
        return [self.search(q, k) for q in queries]


class SumFuser:
    def __init__(self) -> None:
        self.list_names: list[str] = []

    def fuse(self, lists: Mapping[str, list[Candidate]], k: int) -> list[Candidate]:
        self.list_names = list(lists)
        totals: dict[str, float] = {}
        for candidates in lists.values():
            for c in candidates:
                totals[c.passage_id] = totals.get(c.passage_id, 0.0) + c.score
        return ranked(totals, "fused", k)


class FixedRewriter:
    def __init__(self, texts: list[str]) -> None:
        self._texts = texts

    def rewrite(self, query: Query) -> list[str]:
        return self._texts


class ReverseReranker:
    """Reverses the order, which makes it obvious whether reranking was applied."""

    def __init__(self) -> None:
        self.query: Query | None = None
        self.n_seen = 0

    def rerank(self, query: Query, candidates: Sequence[Candidate], k: int) -> list[Candidate]:
        self.query, self.n_seen = query, len(candidates)
        return [
            c.model_copy(update={"score": float(-i)}) for i, c in enumerate(reversed(candidates))
        ][:k]


class RawRetriever:
    """Returns exactly the given candidates, however wrong they are."""

    def __init__(self, candidates: list[Candidate]) -> None:
        self._candidates = candidates

    def search(self, query: Query, k: int) -> list[Candidate]:
        return self._candidates

    def search_batch(self, queries: Sequence[Query], k: int) -> list[list[Candidate]]:
        return [self._candidates for _ in queries]
