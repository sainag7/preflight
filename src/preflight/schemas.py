"""Shared data contracts. Lead-owned: change only with a DECISIONS.md entry.

Every workstream exchanges these types and nothing else, so parallel work can be
integrated without renegotiating shapes. Models are frozen (a stage returns new
objects instead of mutating another stage's output) and reject unknown fields (a
typo fails loudly instead of being dropped).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import date as Date
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, model_validator

Source = Literal["stella", "ntrs", "llis", "standard"]
QueryType = Literal["TCQ", "TAQ", "llis", "user"]
Support = Literal["supported", "unsupported", "unverified"]


Corpus = Literal["stella", "stella_dev_corpus", "product", "fixture"]

# The one STELLA release we report on. Moving to another needs a DECISIONS.md entry.
STELLA_REVISION = "e6d07c0aa574d503651810fc107e0df65f26d516"
STELLA_PASSAGES = 2_405_044


class Contract(BaseModel):
    """Base for every shared type."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def config_digest(config: Mapping[str, Any]) -> str:
    """Identity of a resolved config. The id is left out so a rename changes nothing."""
    body = json.dumps({k: v for k, v in config.items() if k != "id"}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


class Document(Contract):
    doc_id: str
    source: Source
    title: str = ""
    # STELLA passages have no known public record, so a URL cannot be required.
    url: str | None = None
    date: Date | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Passage(Contract):
    passage_id: str
    doc_id: str
    text: str
    source: Source
    section: str | None = None
    # Position within the document, so neighbouring passages can be found.
    ordinal: int | None = Field(default=None, ge=0)
    # Human-readable place in the source, e.g. "p. 12" or "4.2.1". Standards are
    # cited by clause, which a passage ID alone cannot express.
    locator: str | None = None


class Query(Contract):
    query_id: str
    text: str = Field(min_length=1)
    qtype: QueryType
    # The TCQ and TAQ queries for one STELLA passage share a group_id.
    group_id: str | None = None
    # Splits and resampling use the source document: passages from one document
    # are correlated, and must never sit on both sides of the dev/test split.
    source_doc_id: str | None = None
    intent: str | None = None
    # Set on rewritten queries, so traces show which query produced a candidate.
    parent_query_id: str | None = None


class Qrel(Contract):
    query_id: str
    passage_id: str
    relevance: int = Field(ge=0)


class Candidate(Contract):
    passage_id: str
    # NaN compares false with everything, so one would silently scramble a sort.
    score: FiniteFloat
    # Raw score per stage, kept for the "why this result" panel and for ablations.
    stage_scores: dict[str, float] = Field(default_factory=dict)


class RetrievalResult(Contract):
    query_id: str
    candidates: list[Candidate]
    # Empty for batched runs: time per batch divided by its size is not a latency.
    timings_ms: dict[str, float]
    config_id: str


class AnswerSentence(Contract):
    text: str
    citations: list[str] = Field(description="passage_ids")
    support: Support = "unverified"
    support_score: float | None = None

    @model_validator(mode="after")
    def _support_needs_a_citation(self) -> Self:
        if self.support == "supported" and not self.citations:
            raise ValueError("a sentence with no citations cannot be 'supported'")
        return self


class Answer(Contract):
    sentences: list[AnswerSentence]
    abstained: bool
    abstain_reason: str | None = None
    trace_id: str

    @model_validator(mode="after")
    def _abstention_is_explicit(self) -> Self:
        if self.abstained and (self.sentences or not self.abstain_reason):
            raise ValueError("an abstention has a reason and no sentences")
        if not self.abstained and not self.sentences:
            raise ValueError("an answer with no sentences must be an abstention")
        return self


class LLMResponse(Contract):
    text: str
    # Structured output, when a schema was requested.
    parsed: dict[str, Any] | None = None
    model_id: str
    # Callers must check this: a refusal is a normal response, not an exception.
    stop_reason: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: float = Field(ge=0)
    cache_hit: bool = False


class DatasetRef(Contract):
    name: Corpus
    # A Hub commit or content hash: "main" or "unknown" would not be reproducible.
    revision: str = Field(pattern=r"^([0-9a-f]{7,64}|fixture-\S+)$")
    n_passages: int = Field(gt=0)
    # False for the 200k-distractor development corpus, whose scores are inflated.
    is_full_corpus: bool

    @model_validator(mode="after")
    def _is_what_it_claims(self) -> Self:
        if self.revision.startswith("fixture-") != (self.name == "fixture"):
            raise ValueError("fixture revisions and the fixture corpus go together")
        if self.is_full_corpus and self.name not in ("stella", "product"):
            raise ValueError(f"corpus '{self.name}' cannot be recorded as a full corpus")
        # A partly built index would otherwise score higher and look like progress.
        if (
            self.is_full_corpus
            and self.name == "stella"
            and (self.revision, self.n_passages) != (STELLA_REVISION, STELLA_PASSAGES)
        ):
            raise ValueError("full STELLA means every passage of the pinned revision")
        return self


class IndexMeta(Contract):
    """Stored next to an index, so a run describes what it actually searched."""

    dataset: DatasetRef
    impl: str
    impl_version: str
    params: dict[str, Any] = Field(default_factory=dict)
    hardware: str
    built_at: AwareDatetime
    build_seconds: float = Field(ge=0)
    size_bytes: int = Field(gt=0)


class RunManifest(Contract):
    """Everything needed to reproduce or distrust a number."""

    # Becomes a directory name, so no path separators.
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    # The code as it was when the run *started*.
    git_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    # True if code was uncommitted, or changed at any point during the run.
    git_dirty: bool
    command: str
    config: dict[str, Any]
    config_hash: str
    dataset: DatasetRef
    split: Literal["dev", "test", "full", "fixture"]
    split_hash: str | None = None
    # "test" is deliberately not a legal value: tuning on the reporting split
    # cannot even be recorded.
    tuned_on: Literal["none", "dev"]
    model_ids: dict[str, str] = Field(default_factory=dict, description="name -> pinned revision")
    hardware: str
    started_at: AwareDatetime
    finished_at: AwareDatetime
    llm_cost_usd: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("finished_at is before started_at")
        if config_digest(self.config) != self.config_hash:
            raise ValueError("config_hash does not match config")
        # A run tuned on dev is only meaningful if we know which queries dev was.
        if (self.split in ("dev", "test") or self.tuned_on == "dev") and not self.split_hash:
            raise ValueError("dev, test and tuned runs must record the split file's hash")
        corpus = self.config.get("corpus")
        if corpus != self.dataset.name:
            raise ValueError(f"config says corpus '{corpus}', dataset is '{self.dataset.name}'")
        if (corpus == "fixture") != (self.split == "fixture"):
            raise ValueError("the fixture corpus and the fixture split go together")
        return self

    @property
    def is_reportable(self) -> bool:
        """Whether this run may back a headline number."""
        return not self.git_dirty and self.dataset.is_full_corpus and self.split in ("test", "full")

    @property
    def caveat(self) -> str | None:
        """Text that must appear next to this run's numbers in any table."""
        if self.tuned_on == "dev" and self.split == "full":
            return "tuned on the dev part (about 30%) of these queries"
        return None
