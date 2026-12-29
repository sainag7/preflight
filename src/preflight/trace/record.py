"""What a trace holds: enough to see later why an answer came out as it did."""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, Field

from preflight.generate.answer import Evidence
from preflight.generate.verify import Check
from preflight.schemas import Answer, Candidate, Contract, LLMResponse

# "answered", or why not:
#   no_match     search found nothing close enough, so no model was asked
#   not_covered  the writer read the passages and found no answer in them
#   declined     the model refused the question
#   over_budget  the spending cap would have been passed
#   failed       an error, or a reply that was cut off
Outcome = Literal["answered", "no_match", "not_covered", "declined", "over_budget", "failed"]
# An abstention is a decision about the question. The others say that something went wrong.
ABSTAINED = frozenset({"no_match", "not_covered", "declined"})


class Trace(Contract):
    trace_id: str
    created_at: AwareDatetime
    query: str
    # Set for batch runs, so a trace leads back to its question and to who wrote it.
    question_id: str | None = None
    written_by: Literal["ai", "stella", "people"] | None = None

    search_config: str
    corpus_revision: str
    candidates: list[Candidate]
    timings_ms: dict[str, float]

    # The rest is empty for a search without an answer.
    outcome: Outcome | None = None
    answer_config: str | None = None
    # A digest of the config and of both prompts. Any change to either gives another one.
    answer_version: str | None = None
    # -inf is not valid JSON, so nothing found is None.
    confidence: float | None = None
    passages: list[Evidence] = Field(default_factory=list)
    answer: Answer | None = None
    written: LLMResponse | None = None
    checks: list[Check] = Field(default_factory=list)
    error: str | None = None

    @property
    def cost_usd(self) -> float:
        """What this trace added to the bill. A reply from the cache was paid for earlier."""
        replies = [self.written, *(c.response for c in self.checks)]
        return sum(r.cost_usd for r in replies if r and not r.cache_hit)
