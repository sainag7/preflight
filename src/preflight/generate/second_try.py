"""Searches once more, in NASA's words, when the first search led to no answer.

Students ask which metals corrode when they touch, and the standard says "galvanic corrosion". A
question that already has an answer doesn't get this, so it costs and waits no more than before. A
question on another subject does get it, and the same two checks have to turn it away again: the
score, and the writer.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from preflight.config import ModelConfig
from preflight.eval.questions import Question
from preflight.generate.answerer import Answerer, Found
from preflight.interfaces import LLMClient
from preflight.retrieve.rewrite import SECOND_TRY, LLMRewriter, read
from preflight.schemas import LLMResponse, Query
from preflight.trace.record import ABSTAINED, Trace

# "declined" is left out: a model refused the question, and other words shouldn't get around that.
AGAIN = frozenset({"no_match", "not_covered"})
AT_ONCE = 4

log = logging.getLogger(__name__)


class SecondTry:
    def __init__(
        self,
        answerer: Answerer,
        client: LLMClient,
        model: ModelConfig,
        search: Callable[[str], Found],
    ) -> None:
        self._answerer = answerer
        self._rewriter = LLMRewriter(client, model, SECOND_TRY)
        self._search = search

    def run(self, asked: Sequence[tuple[Question, Trace]]) -> list[Trace]:
        """In the same order. A question keeps its first result unless the second try finished."""
        out = [trace for _, trace in asked]
        turns = [n for n, trace in enumerate(out) if trace.outcome in AGAIN]
        with ThreadPoolExecutor(AT_ONCE) as pool:
            replies = list(pool.map(self._ask, [out[n].query for n in turns]))
            # Here and not in the pool: the search engine belongs to one thread.
            ready = [
                (n, asked[n][0], found)
                for n, reply in zip(turns, replies, strict=True)
                if reply
                and (words := read(reply))
                and (found := self._found(out[n].query, words[0], reply))
            ]
            answers = pool.map(
                lambda r: self._answerer.check(self._answerer.write(r[2], r[1])), ready
            )
            for (n, _, _), trace in zip(ready, answers, strict=True):
                if trace.outcome == "answered" or trace.outcome in ABSTAINED:
                    out[n] = trace
        return out

    def _ask(self, question: str) -> LLMResponse | None:
        try:
            return self._rewriter.ask(Query(query_id="again", text=question, qtype="user"))
        except Exception as error:
            # The first result still stands.
            log.warning("could not reword a question: %s", type(error).__name__)
            return None

    def _found(self, question: str, words: str, reply: LLMResponse) -> Found | None:
        try:
            found = self._search(words)
        except Exception as error:
            # One bad search must not lose the answers that were already paid for.
            log.warning("could not search again: %s", type(error).__name__)
            return None
        # The writer gets the reader's own question. The rewording is only for searching.
        return dataclasses.replace(found, query=question, searched_for=words, rewrite=reply)
