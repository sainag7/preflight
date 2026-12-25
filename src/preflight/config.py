"""Pipeline configuration: one YAML file is one ablation rung.

`params` is a free-form dict per stage on purpose: a workstream can add a knob to
its own stage without a contract change, and the full resolved config still lands
in the run manifest.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, model_validator

from preflight.schemas import Contract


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
    id: str
    corpus: Literal["stella", "stella_dev_corpus", "product", "fixture"]
    retrievers: dict[str, RetrieverConfig] = Field(min_length=1)
    fusion: FusionConfig | None = None
    rewrite: RewriteConfig | None = None
    rerank: RerankConfig | None = None

    @model_validator(mode="after")
    def _several_lists_need_fusion(self) -> Self:
        if any("@" in name for name in self.retrievers):
            raise ValueError("retriever names cannot contain '@' (reserved for rewrites)")
        # A rewriter may return several queries, so it always needs a fuser.
        if (len(self.retrievers) > 1 or self.rewrite) and self.fusion is None:
            raise ValueError("more than one ranked list needs a fusion stage")
        return self

    @property
    def config_hash(self) -> str:
        """Identity of the resolved config; the id is excluded so renames don't matter."""
        body = json.dumps(self.model_dump(mode="json", exclude={"id"}), sort_keys=True)
        return hashlib.sha256(body.encode()).hexdigest()[:16]

    @classmethod
    def from_yaml(cls, path: str | Path) -> Self:
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))
