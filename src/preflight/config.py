"""Pipeline configuration: one YAML file is one ablation rung.

`params` is a free-form dict per stage on purpose: a workstream can add a knob to
its own stage without a contract change, and the full resolved config still lands
in the run manifest.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, FiniteFloat, model_validator

from preflight.schemas import Contract, Corpus, config_digest

# Used as keys next to retriever names in RetrievalResult.timings_ms.
# "passages" is the text store, listed next to the retrievers in a manifest.
STAGE_NAMES = frozenset({"rewrite", "fusion", "rerank", "total", "passages"})


class RetrieverConfig(Contract):
    impl: str
    top_k: int = Field(gt=0)
    params: dict[str, Any] = Field(default_factory=dict)


class FusionConfig(Contract):
    method: str
    top_k: int = Field(gt=0)
    params: dict[str, Any] = Field(default_factory=dict)


class RewriteConfig(Contract):
    method: str
    # Keeping the original query protects terminology that a rewrite might drop.
    keep_original: bool = True
    params: dict[str, Any] = Field(default_factory=dict)


class RerankConfig(Contract):
    method: str
    top_k: int = Field(gt=0, description="how many candidates the reranker sees")
    out_k: int = Field(gt=0)
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _cannot_return_more_than_it_sees(self) -> Self:
        if self.out_k > self.top_k:
            raise ValueError("rerank.out_k cannot exceed rerank.top_k")
        return self


class PipelineConfig(Contract):
    # Part of the run directory name, so no path separators.
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    corpus: Corpus
    retrievers: dict[str, RetrieverConfig] = Field(min_length=1)
    fusion: FusionConfig | None = None
    rewrite: RewriteConfig | None = None
    rerank: RerankConfig | None = None

    @model_validator(mode="after")
    def _stages_fit_together(self) -> Self:
        for name in self.retrievers:
            if "@" in name or name in STAGE_NAMES:
                raise ValueError(f"retriever name '{name}' is reserved")
        # A rewriter may return several queries, so it always needs a fuser.
        if (len(self.retrievers) > 1 or self.rewrite) and self.fusion is None:
            raise ValueError("more than one ranked list needs a fusion stage")
        if self.rerank and self.rerank.top_k > self.pool_size:
            # Otherwise a "rerank top 100" rung could quietly rerank only 10.
            raise ValueError(
                f"rerank.top_k={self.rerank.top_k}, but only {self.pool_size} candidates reach it"
            )
        return self

    @property
    def pool_size(self) -> int:
        """The most candidates that can come out of retrieval, before reranking."""
        depth = sum(r.top_k for r in self.retrievers.values())
        if not self.fusion:
            return depth
        # The number of rewrites isn't known here, so depth is only a cap without them.
        return self.fusion.top_k if self.rewrite else min(self.fusion.top_k, depth)

    @property
    def config_hash(self) -> str:
        return config_digest(self.model_dump(mode="json"))

    @classmethod
    def from_yaml(cls, path: str | Path) -> Self:
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))


class ModelConfig(Contract):
    name: str
    # Thinking counts towards this, so it is far above the length of the text we want.
    max_tokens: int = Field(gt=0)
    effort: Literal["low", "medium", "high"]


class AnswerConfig(Contract):
    """How answers are written and checked. Separate from the search config, which the benchmark
    shares, so changing a prompt can never look like a new retrieval system.
    """

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    passages: int = Field(gt=0, le=20)
    min_confidence: FiniteFloat
    unsupported: Literal["flag", "drop"]
    writer: ModelConfig
    checker: ModelConfig
    # Rewords a question that got no answer, for one more search. None means no second search.
    second_try: ModelConfig | None = None

    @model_validator(mode="after")
    def _checks_with_another_model(self) -> Self:
        if self.writer.name == self.checker.name:
            raise ValueError("the checker must not be the model that wrote the answer")
        return self

    @property
    def config_hash(self) -> str:
        # Without empty fields, so answers written before a field existed keep their version.
        return config_digest(self.model_dump(mode="json", exclude_none=True))

    @classmethod
    def from_yaml(cls, path: str | Path) -> Self:
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))
