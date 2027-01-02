"""What the search API sends and accepts. The web app's types mirror these (web/lib/types.ts)."""

from __future__ import annotations

from datetime import date as Date
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints

from preflight.schemas import Contract, Support
from preflight.trace.record import Outcome

MAX_QUERY = 500
MAX_COMMENT = 1000
# Each item is a full search, so a long list would hold everyone else up.
MAX_ITEMS = 10


def _storable(value: object) -> object:
    """Half of an emoji is valid JSON but no database or reply can hold it."""
    return value.encode("utf-8", "replace").decode() if isinstance(value, str) else value


QueryText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUERY),
    BeforeValidator(_storable),
]


class SearchRequest(Contract):
    query: QueryText
    k: int = Field(default=10, ge=1, le=20, description="how many documents to return")


class ReviewRequest(Contract):
    items: list[QueryText] = Field(min_length=1, max_length=MAX_ITEMS)
    k: int = Field(default=3, ge=1, le=5)


class Scores(Contract):
    """For the "why this result" panel. Only comparable within one search."""

    # Lucene's BM25 score, and its rank among the candidates.
    keyword: float
    keyword_rank: int
    # The cross-encoder's raw output, and its rank.
    reader: float | None
    reader_rank: int | None
    # What the results are ordered by.
    combined: float


class PassageHit(Contract):
    passage_id: str
    text: str
    section: str | None
    locator: str | None
    # Opens the PDF at the cited page when there is one.
    url: str
    scores: Scores


class SourceInfo(Contract):
    doc_id: str
    source: Literal["ntrs", "standard", "llis"]
    title: str
    url: str
    date: Date | None
    # "NASA-STD-5001 B w/Change 3" or "Technical Memorandum (TM)"
    label: str
    authors: list[str]
    note: str | None


class SourceResult(Contract):
    source: SourceInfo
    # Best first. More than one when a document matched in several places.
    passages: list[PassageHit]


class SearchResponse(Contract):
    query: str
    results: list[SourceResult]
    timings_ms: dict[str, float]
    config_id: str
    # For feedback. None if this server saves no searches.
    trace_id: str | None


class ReviewResponse(Contract):
    items: list[SearchResponse]


class PassageView(Contract):
    source: SourceInfo
    passage_id: str
    text: str
    section: str | None
    locator: str | None
    url: str


class AnswerRequest(Contract):
    query: QueryText


class SentenceView(Contract):
    text: str
    # Positions in `sources`, counted from 1.
    sources: list[int]
    support: Support


class AnswerResponse(Contract):
    """Sent twice for one answer: when it is written, and again once its sentences are checked."""

    outcome: Outcome
    # False while the check is still running.
    done: bool
    sentences: list[SentenceView]
    # Only the cited passages, in the order they are first cited.
    sources: list[PassageView]
    trace_id: str


class FeedbackRequest(Contract):
    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    helpful: bool
    comment: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, max_length=MAX_COMMENT),
            BeforeValidator(_storable),
        ]
        | None
    ) = None


class Saved(Contract):
    saved: bool


class Stats(Contract):
    """Counts only. Nobody can read a question or a comment here."""

    searches: int
    # None before the first search.
    p50_ms: float | None
    p95_ms: float | None
    feedback: int
    helpful: int
    spent_today_usd: float
    # Files of earlier servers that the counts leave out.
    unreadable_files: int


class Health(Contract):
    status: Literal["ok"]
    # Whether this server can write answers. Without a budget it only searches.
    answers: bool
    config_id: str
    documents: int
    passages: int
    corpus_revision: str
