"""Stage interfaces. Lead-owned: change only with a DECISIONS.md entry.

These are Protocols, not base classes, so an implementation needs no import from
here and tests can pass in small fakes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray

from preflight.schemas import Candidate, LLMResponse, Query

Vectors = NDArray[np.floating[Any]]


@runtime_checkable
class Embedder(Protocol):
    """Queries and passages have separate methods because many models need a prefix
    on only one side. A single embed() lets a caller forget it, which lowers
    accuracy without raising an error.
    """

    @property
    def model_id(self) -> str: ...

    @property
    def dim(self) -> int: ...

    def embed_queries(self, texts: Sequence[str]) -> Vectors: ...

    def embed_passages(self, texts: Sequence[str]) -> Vectors: ...


@runtime_checkable
class Retriever(Protocol):
    """Results are sorted by descending score, ties broken by passage_id, so equal
    scores cannot make a metric change between runs. Every stage follows this rule
    and the pipeline enforces it (`retrieve/checks.py`).
    """

    def search(self, query: Query, k: int) -> list[Candidate]: ...

    # One result list per query, in input order. Exact search over 2.4M vectors is
    # far cheaper when a whole batch shares each pass over the data.
    def search_batch(self, queries: Sequence[Query], k: int) -> list[list[Candidate]]: ...


@runtime_checkable
class Fuser(Protocol):
    """`lists` is keyed by retriever name ("bm25"), with "@rwN" appended for the
    Nth rewritten query ("bm25@rw1"). See `base_name`.
    """

    def fuse(self, lists: Mapping[str, list[Candidate]], k: int) -> list[Candidate]: ...


@runtime_checkable
class QueryRewriter(Protocol):
    def rewrite(self, query: Query) -> list[str]: ...


@runtime_checkable
class Reranker(Protocol):
    """Returns its own scores: keeping the input scores would contradict the new order."""

    def rerank(self, query: Query, candidates: Sequence[Candidate], k: int) -> list[Candidate]: ...


@runtime_checkable
class BatchRewriter(Protocol):
    """Optional for a rewriter that waits on a network, so a benchmark can overlap the waits.
    Must return what `rewrite` would for each query, in order.
    """

    def rewrite_batch(self, queries: Sequence[Query]) -> list[list[str]]: ...


@runtime_checkable
class BatchReranker(Protocol):
    """The same for a reranker."""

    def rerank_batch(
        self, queries: Sequence[Query], pools: Sequence[Sequence[Candidate]], k: int
    ) -> list[list[Candidate]]: ...


@runtime_checkable
class LLMClient(Protocol):
    """Implementations cache on (model, system, prompt, schema, params) and check the
    budget *before* a call, raising instead of overspending.
    """

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        system: str | None = None,
        max_tokens: int,
        schema: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> LLMResponse: ...


def base_name(list_name: str) -> str:
    """Map a fusion list name back to its retriever: "bm25@rw1" -> "bm25"."""
    return list_name.split("@", 1)[0]
