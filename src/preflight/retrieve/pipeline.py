"""Composes retrieval stages. Lead-owned.

The pipeline knows only the interfaces: callers pass in the stages and the config
says which are on. That keeps the benchmark and the product on one code path.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from preflight.config import PipelineConfig
from preflight.interfaces import Fuser, QueryRewriter, Reranker, Retriever
from preflight.schemas import Candidate, Query, RetrievalResult


class Pipeline:
    def __init__(
        self,
        config: PipelineConfig,
        retrievers: Mapping[str, Retriever],
        *,
        fuser: Fuser | None = None,
        rewriter: QueryRewriter | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        # A stage that is configured but missing (or the reverse) would label
        # results with the wrong config, so refuse to start.
        if set(retrievers) != set(config.retrievers):
            raise ValueError(
                f"config retrievers {sorted(config.retrievers)} != given {sorted(retrievers)}"
            )
        for name, wanted, given in (
            ("fusion", config.fusion, fuser),
            ("rewrite", config.rewrite, rewriter),
            ("rerank", config.rerank, reranker),
        ):
            if (wanted is None) != (given is None):
                raise ValueError(f"stage '{name}' must be both configured and provided, or neither")
        self.config = config
        self._retrievers = retrievers
        self._fuser = fuser
        self._rewriter = rewriter
        self._reranker = reranker

    def run(self, query: Query) -> RetrievalResult:
        cfg = self.config
        timings: dict[str, float] = {}
        with _timed(timings, "total"):
            variants = self._variants(query, timings)
            lists: dict[str, list[Candidate]] = {}
            for name, retriever in self._retrievers.items():
                with _timed(timings, name):
                    for suffix, variant in variants.items():
                        lists[name + suffix] = retriever.search(variant, cfg.retrievers[name].top_k)

            if self._fuser and cfg.fusion:
                with _timed(timings, "fusion"):
                    candidates = self._fuser.fuse(lists, cfg.fusion.top_k)
            else:
                (candidates,) = lists.values()

            if self._reranker and cfg.rerank:
                with _timed(timings, "rerank"):
                    # Rerank against the user's own words, not a rewrite.
                    candidates = self._reranker.rerank(
                        query, candidates[: cfg.rerank.top_k], cfg.rerank.out_k
                    )
        return RetrievalResult(
            query_id=query.query_id, candidates=candidates, timings_ms=timings, config_id=cfg.id
        )

    def _variants(self, query: Query, timings: dict[str, float]) -> dict[str, Query]:
        """Queries to search with, keyed by fusion-list suffix ("" is the original)."""
        if not (self._rewriter and self.config.rewrite):
            return {"": query}
        with _timed(timings, "rewrite"):
            texts = self._rewriter.rewrite(query)
        variants = {
            f"@rw{i}": query.model_copy(
                update={
                    "query_id": f"{query.query_id}@rw{i}",
                    "text": text,
                    "parent_query_id": query.query_id,
                }
            )
            for i, text in enumerate(texts, start=1)
        }
        # A rewriter that returns nothing must not leave the user with no search.
        if self.config.rewrite.keep_original or not variants:
            variants = {"": query, **variants}
        return variants


@contextmanager
def _timed(timings: dict[str, float], stage: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[stage] = (time.perf_counter() - start) * 1000
