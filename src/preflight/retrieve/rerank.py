"""Second-stage ranking: a slower model reads the query and each passage together.

Search scores a passage without ever seeing it next to the query. A cross-encoder reads both
at once, which is more accurate and far slower, so it only sees the first stage's best.

PyTorch is an optional extra, so it is imported only when a model is loaded.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any, Protocol

from preflight.retrieve.fusion import rescale
from preflight.schemas import Candidate, Query


@dataclass(frozen=True)
class RerankerSpec:
    hub_id: str
    revision: str

    @property
    def model_id(self) -> str:
        return f"{self.hub_id}@{self.revision}"


# Smallest and fastest first. All three are Apache 2.0.
RERANKERS = {
    "minilm-l6": RerankerSpec(
        "cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a"
    ),
    "gte-modernbert": RerankerSpec(
        "Alibaba-NLP/gte-reranker-modernbert-base", "f7481e6055501a30fb19d090657df9ec1f79ab2c"
    ),
    "bge-v2-m3": RerankerSpec(
        "BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    ),
}


class Texts(Protocol):
    def texts(self, passage_ids: Sequence[str]) -> list[str]: ...


class Scorer(Protocol):
    def scores(self, query: str, passages: Sequence[str]) -> list[float]: ...


class CrossEncoderScorer:
    """Relevance of each passage to the query; higher is better, with no fixed range.

    No defaults, so the config and the manifest record every setting that can move a score.
    """

    def __init__(self, model: str, *, device: str, batch_size: int, max_length: int) -> None:
        import torch  # pyright: ignore[reportMissingImports]
        from sentence_transformers import CrossEncoder  # pyright: ignore[reportMissingImports]

        spec = RERANKERS[model]
        self._torch = torch
        self._device = device
        self._batch_size = batch_size
        self._model: Any = CrossEncoder(
            spec.hub_id,
            revision=spec.revision,
            device=device,
            max_length=max_length,
            local_files_only=True,
            model_kwargs={"dtype": torch.float32 if device == "cpu" else torch.float16},
            # The raw output. The usual squashing to 0..1 rounds confident scores together.
            activation_fn=torch.nn.Identity(),
        )

    def scores(self, query: str, passages: Sequence[str]) -> list[float]:
        out: list[float] = []
        # Padding shifts a score slightly, so it depends on which passages share its batch.
        # Fixed batches in first-stage order make the top 50 score the same whether 50 or 100
        # are read. `predict` would sort by length if it were given everything at once.
        for batch in batched(passages, self._batch_size):
            pairs = [(query, p) for p in batch]
            scores = self._model.predict(
                pairs, batch_size=self._batch_size, show_progress_bar=False
            )
            out += [float(s) for s in scores]
        if self._device == "mps":
            # Otherwise the allocator's cache keeps growing over a long run.
            self._torch.mps.empty_cache()
        return out


class CrossEncoderReranker:
    """Implements `Reranker`. The final score is a weighted average of the cross-encoder's score
    and the first stage's, each rescaled to 0..1 within this query's candidates.

    `weight` is the cross-encoder's share. At 1 the first stage only chooses the candidates.
    """

    def __init__(self, scorer: Scorer, store: Texts, *, weight: float) -> None:
        if not 0 <= weight <= 1:
            raise ValueError(f"weight must be between 0 and 1, got {weight}")
        self._scorer = scorer
        self._store = store
        self._weight = weight

    def rerank(self, query: Query, candidates: Sequence[Candidate], k: int) -> list[Candidate]:
        if not candidates:
            return []
        texts = self._store.texts([c.passage_id for c in candidates])
        return blend(candidates, self._scorer.scores(query.text, texts), self._weight)[:k]


def blend(
    candidates: Sequence[Candidate], scores: Sequence[float], weight: float
) -> list[Candidate]:
    """Every candidate, in its new order. Separate, so tuning can try weights without rescoring."""
    ours = rescale(scores)
    before = rescale([c.score for c in candidates])
    ranked = [
        c.model_copy(
            update={
                "score": weight * new + (1 - weight) * old,
                "stage_scores": c.stage_scores | {"rerank": raw},
            }
        )
        for c, raw, new, old in zip(candidates, scores, ours, before, strict=True)
    ]
    return sorted(ranked, key=lambda c: (-c.score, c.passage_id))
