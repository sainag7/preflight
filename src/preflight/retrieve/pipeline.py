"""Composes retrieval stages. Lead-owned.

The pipeline knows only the interfaces: callers pass in the stages and the config
says which are on. That keeps the benchmark and the product on one code path.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

from preflight.config import PipelineConfig
from preflight.interfaces import (
    BatchReranker,
    BatchRewriter,
    Fuser,
    QueryRewriter,
    Reranker,
    Retriever,
)
from preflight.retrieve.checks import check_ranking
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
        """Answer one query with per-stage latency. Use this for any latency number."""
        timings: dict[str, float] = {}
        with _timed(timings, "total"):
            (candidates,) = self._execute([query], timings)
        return self._result(query, candidates, timings)

    def run_batch(self, queries: Sequence[Query]) -> list[RetrievalResult]:
        """Same rankings as `run`, sharing each pass over the index across queries.

        Reports no timings: a share of a batch's time is not what a user would wait.
        """
        if not queries:
            return []
        ranked = self._execute(queries, {})
        return [self._result(q, c, {}) for q, c in zip(queries, ranked, strict=True)]

    def _result(
        self, query: Query, candidates: list[Candidate], timings: dict[str, float]
    ) -> RetrievalResult:
        return RetrievalResult(
            query_id=query.query_id,
            candidates=candidates,
            timings_ms=timings,
            config_id=self.config.id,
        )

    def _execute(
        self, queries: Sequence[Query], timings: dict[str, float]
    ) -> list[list[Candidate]]:
        cfg = self.config
        variants = self._variants(queries, timings)
        flat = [(i, suffix, v) for i, vs in enumerate(variants) for suffix, v in vs.items()]

        lists: list[dict[str, list[Candidate]]] = [{} for _ in queries]
        for name, retriever in self._retrievers.items():
            k = cfg.retrievers[name].top_k
            with _timed(timings, name):
                if len(flat) == 1:
                    found = [retriever.search(flat[0][2], k)]
                else:
                    found = retriever.search_batch([v for _, _, v in flat], k)
            for (i, suffix, _), candidates in zip(flat, found, strict=True):
                lists[i][name + suffix] = check_ranking(name, candidates, k)

        ranked = [self._fuse(by_name, timings) for by_name in lists]
        if not (self._reranker and cfg.rerank):
            return ranked
        pools, k = [found[: cfg.rerank.top_k] for found in ranked], cfg.rerank.out_k
        with _timed(timings, "rerank"):
            # Rerank against the user's own words, not a rewrite.
            if len(queries) > 1 and isinstance(self._reranker, BatchReranker):
                outs = self._reranker.rerank_batch(queries, pools, k)
            else:
                outs = [
                    self._reranker.rerank(q, pool, k)
                    for q, pool in zip(queries, pools, strict=True)
                ]
        return [
            check_ranking("rerank", out, k, allowed=[c.passage_id for c in pool])
            for out, pool in zip(outs, pools, strict=True)
        ]

    def _fuse(
        self, lists: dict[str, list[Candidate]], timings: dict[str, float]
    ) -> list[Candidate]:
        if not (self._fuser and self.config.fusion):
            (only,) = lists.values()
            return only
        k = self.config.fusion.top_k
        with _timed(timings, "fusion"):
            fused = self._fuser.fuse(lists, k)
        return check_ranking(
            "fusion", fused, k, allowed={c.passage_id for lst in lists.values() for c in lst}
        )

    def _variants(
        self, queries: Sequence[Query], timings: dict[str, float]
    ) -> list[dict[str, Query]]:
        if not (self._rewriter and self.config.rewrite):
            return [{"": q} for q in queries]
        with _timed(timings, "rewrite"):
            if len(queries) > 1 and isinstance(self._rewriter, BatchRewriter):
                texts = self._rewriter.rewrite_batch(queries)
            else:
                texts = [self._rewriter.rewrite(q) for q in queries]
        keep = self.config.rewrite.keep_original
        return [_with_rewrites(q, t, keep) for q, t in zip(queries, texts, strict=True)]


def _with_rewrites(query: Query, texts: Sequence[str], keep_original: bool) -> dict[str, Query]:
    """Queries to search with, keyed by fusion-list suffix ("" is the original)."""
    # A repeated query would be counted twice by fusion, so drop blanks and repeats.
    seen = {_normalized(query.text)} if keep_original else set()
    variants: dict[str, Query] = {"": query} if keep_original else {}
    for text in texts:
        if not text.strip() or _normalized(text) in seen:
            continue
        seen.add(_normalized(text))
        suffix = f"@rw{len(variants) + (0 if keep_original else 1)}"
        variants[suffix] = query.model_copy(
            update={
                "query_id": query.query_id + suffix,
                "text": text,
                "parent_query_id": query.query_id,
            }
        )
    # A rewriter that returns nothing must not leave the user with no search.
    return variants or {"": query}


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


@contextmanager
def _timed(timings: dict[str, float], stage: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[stage] = (time.perf_counter() - start) * 1000
