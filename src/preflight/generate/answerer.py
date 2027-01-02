"""Runs the steps of an answer and records them: is there anything to go on, write, check.

Two calls instead of one, so the app can show the answer while its citations are being checked.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import sqlite3
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from preflight.config import AnswerConfig
from preflight.eval.questions import Question
from preflight.generate import answer, verify
from preflight.generate.answer import AnswerWriter, Evidence
from preflight.generate.verify import CitationChecker
from preflight.interfaces import LLMClient
from preflight.llm.budget import BudgetExceeded
from preflight.retrieve import rewrite
from preflight.schemas import Answer, AnswerSentence, LLMResponse, RetrievalResult
from preflight.trace.record import ABSTAINED, Outcome, Trace, running_code
from preflight.trace.store import TraceStore

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Found:
    """What search hands over: everything an answer needs, so no index is touched after it."""

    query: str
    result: RetrievalResult
    corpus_revision: str
    passages: tuple[Evidence, ...]
    confidence: float
    # Set on a second try: the words that were searched for, and the reply they came from.
    searched_for: str | None = None
    rewrite: LLMResponse | None = None


class Answerer:
    def __init__(self, client: LLMClient, config: AnswerConfig, traces: TraceStore) -> None:
        self.config = config
        self._writer = AnswerWriter(client, config.writer)
        self._checker = CitationChecker(client, config.checker)
        self._traces = traces

    def write(self, found: Found, question: Question | None = None) -> Trace:
        """The answer before its check, or the reason there is none. Never raises for a failed
        call: the search results are still worth showing.
        """
        trace = record(found, question).model_copy(
            update={
                "answer_config": self.config,
                "answer_version": version(self.config),
                "confidence": found.confidence if math.isfinite(found.confidence) else None,
                "passages": list(found.passages),
            }
        )
        if not found.passages or found.confidence < self.config.min_confidence:
            return self._finish(trace, "no_match")
        start = time.perf_counter()
        try:
            draft = self._writer.write(found.query, found.passages)
        except BudgetExceeded as error:
            log.warning("no answer: %s", error)
            return self._finish(trace, "over_budget", error=type(error).__name__)
        except Exception as error:
            log.exception("the answer could not be written")
            return self._finish(trace, "failed", error=type(error).__name__)
        trace = trace.model_copy(update={"written": draft.response} | _timed(trace, "write", start))
        return self._finish(trace, draft.outcome, draft.sentences)

    def check(self, trace: Trace) -> Trace:
        """The same trace with every cited sentence checked."""
        if trace.answer is None or trace.answer.abstained:
            return trace
        start = time.perf_counter()
        checks = self._checker.check(trace.answer.sentences, trace.passages)
        sentences = verify.apply(trace.answer.sentences, checks)
        # Unsupported sentences stay in the trace whatever readers are shown. Without them, every
        # answer would look fully supported.
        trace = trace.model_copy(update={"checks": checks} | _timed(trace, "check", start))
        return self._finish(trace, "answered", sentences)

    def _finish(
        self,
        trace: Trace,
        outcome: Outcome,
        sentences: Sequence[AnswerSentence] = (),
        error: str | None = None,
    ) -> Trace:
        reply = None
        if sentences or outcome in ABSTAINED:
            reply = Answer(
                sentences=list(sentences),
                abstained=not sentences,
                abstain_reason=None if sentences else outcome,
                trace_id=trace.trace_id,
            )
        done = trace.model_copy(update={"outcome": outcome, "answer": reply, "error": error})
        save(self._traces, done)
        return done


def _timed(trace: Trace, stage: str, start: float) -> dict[str, dict[str, float]]:
    return {"timings_ms": trace.timings_ms | {stage: (time.perf_counter() - start) * 1000}}


def record(found: Found, question: Question | None = None) -> Trace:
    """A trace of the search alone."""
    return Trace(
        trace_id=uuid.uuid4().hex,
        created_at=datetime.now(UTC),
        code=running_code(),
        query=found.query,
        question_id=question.question_id if question else None,
        written_by=question.written_by if question else None,
        search_config=found.result.config_id,
        corpus_revision=found.corpus_revision,
        candidates=found.result.candidates,
        timings_ms=found.result.timings_ms,
        searched_for=found.searched_for,
        rewrite=found.rewrite,
    )


def save(traces: TraceStore, trace: Trace) -> bool:
    """A full disk or a locked file must not cost someone their answer. False if it wasn't saved."""
    try:
        traces.save(trace)
    except (sqlite3.Error, OSError):
        log.exception("a trace could not be saved")
        return False
    return True


def version(config: AnswerConfig) -> str:
    """Answers are only comparable if this matches: it covers the settings and every prompt."""
    parts = [config.config_hash, answer.SYSTEM, answer.SCHEMA, verify.SYSTEM, verify.SCHEMA]
    if config.second_try:
        parts += [rewrite.PROMPTS[rewrite.SECOND_TRY], rewrite.SCHEMA]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]
