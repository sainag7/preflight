"""Exact dense search: compare the query with every passage and keep the best.

No approximate index and no FAISS (D-006), so a score reflects the embedding model and not
an index's shortcuts.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from preflight.index.embed import SentenceTransformerEmbedder
from preflight.index.vectors import VectorIndex
from preflight.interfaces import Embedder, Vectors
from preflight.schemas import Candidate, Query

# Far above single-precision rounding error in a dot product of two unit vectors, so the first
# pass below never drops a passage that belongs in the top k.
MARGIN = 1e-5


def shortlist(blocks: Iterable[Vectors], queries: Vectors, k: int) -> list[NDArray[np.intp]]:
    """Row numbers that could be in each query's top k, ties at the cut included.

    Reads each block once for all queries: reading the vectors costs more than comparing them.
    """
    q = queries.astype(np.float32)
    rows: list[list[NDArray[np.intp]]] = [[] for _ in q]
    scores: list[list[NDArray[np.float32]]] = [[] for _ in q]
    # Per query: a passage scoring below this is already beaten by k others.
    floor = np.full(len(q), -np.inf)

    def compact(j: int) -> None:
        all_rows, all_scores = np.concatenate(rows[j]), np.concatenate(scores[j])
        if len(all_scores) > k:
            floor[j] = np.partition(all_scores, -k)[-k] - MARGIN
            keep = all_scores >= floor[j]
            all_rows, all_scores = all_rows[keep], all_scores[keep]
        rows[j], scores[j] = [all_rows], [all_scores]

    offset = 0
    for block in blocks:
        similarity = q @ block.astype(np.float32).T
        for j, line in enumerate(similarity):
            good = np.flatnonzero(line >= floor[j])
            if len(good):
                rows[j].append(good + offset)
                scores[j].append(line[good])
                compact(j)
        offset += len(block)
    return [np.concatenate(r) if r else np.zeros(0, dtype=np.intp) for r in rows]


class DenseRetriever:
    """Implements `Retriever`. `model` must be the one that built the index: vectors from two
    models can have the same size, and comparing them gives nonsense without an error.
    """

    def __init__(self, index_dir: Path, model: str, embedder: Embedder | None = None) -> None:
        self._index = VectorIndex(index_dir)
        self.meta = self._index.meta
        self._embedder = embedder or SentenceTransformerEmbedder(model)
        if self._embedder.model_id != self.meta.params["model"]:
            raise ValueError(
                f"the index was built with {self.meta.params['model']}, "
                f"not {self._embedder.model_id}"
            )

    def search(self, query: Query, k: int) -> list[Candidate]:
        return self.search_batch([query], k)[0]

    def search_batch(self, queries: Sequence[Query], k: int) -> list[list[Candidate]]:
        if k <= 0:
            raise ValueError(f"k must be positive, got {k}")
        if not queries:
            return []
        vectors = self._embedder.embed_queries([q.text for q in queries])
        found = shortlist(self._index.blocks(), vectors, k)
        return [self._rank(v, rows, k) for v, rows in zip(vectors, found, strict=True)]

    def _rank(self, query: Vectors, rows: NDArray[np.intp], k: int) -> list[Candidate]:
        # The last digits of a single-precision product depend on how many queries share the
        # batch. Scoring the shortlist again in double precision, rounded, makes the result the
        # same for one query as for a thousand.
        exact = np.round(self._index.rows(rows).astype(np.float64) @ query.astype(np.float64), 9)
        hits = [(self._index.passage_ids[r], float(s)) for r, s in zip(rows, exact, strict=True)]
        hits.sort(key=lambda hit: (-hit[1], hit[0]))
        return [Candidate(passage_id=p, score=s, stage_scores={"dense": s}) for p, s in hits[:k]]
