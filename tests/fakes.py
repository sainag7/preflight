"""Small deterministic stand-ins for real stages, used only in tests."""

from __future__ import annotations

import re
import threading
import zlib
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from preflight.interfaces import Vectors
from preflight.schemas import Candidate, LLMResponse, Passage, Query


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


class HashEmbedder:
    """Each word points in its own fixed direction, so shared words make vectors similar."""

    model_id = "fake@1"
    dim = 64

    def embed_queries(self, texts: Sequence[str]) -> Vectors:
        return self.embed_passages(texts)

    def embed_passages(self, texts: Sequence[str]) -> Vectors:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in zip(out, texts, strict=True):
            for word in _tokens(text):
                # Not hash(): Python changes it in every process.
                row += np.random.default_rng(zlib.crc32(word.encode())).normal(size=self.dim)
        return out / np.linalg.norm(out, axis=1, keepdims=True)


class ScriptedLLM:
    """Implements `LLMClient`. Gives each model its own replies in order, repeating the last."""

    def __init__(self, **replies: Sequence[Any]) -> None:
        self._replies = {name: list(r) for name, r in replies.items()}
        self.calls: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def complete(self, *, model: str, prompt: str, **rest: Any) -> LLMResponse:
        with self._lock:
            self.calls.append({"model": model, "prompt": prompt} | rest)
            queue = self._replies[model]
            reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(parsed: dict[str, Any] | None, stop: str = "end_turn", cost: float = 0.01) -> LLMResponse:
    return LLMResponse(
        text="",
        parsed=parsed,
        model_id="fake",
        stop_reason=stop,
        input_tokens=1,
        output_tokens=1,
        cost_usd=cost,
    )
