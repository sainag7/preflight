"""What a batch of LLM calls would cost, worked out before anything is spent."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from preflight.config import AnswerConfig
from preflight.generate import answer, verify
from preflight.generate.answer import MAX_SENTENCE_CHARS, MAX_SENTENCES
from preflight.generate.answerer import Found
from preflight.llm.budget import PRICES
from preflight.llm.cache import DiskCache
from preflight.llm.client import build_request, most_usd, request_bytes
from preflight.retrieve import rewrite
from preflight.schemas import LLMResponse

# From the first paid runs, 2026-12-30, rounded towards a higher price. Real requests averaged 2.5
# to 2.8 bytes a token, and thinking counts as output.
BYTES_PER_TOKEN = 2.5
WRITER_OUTPUT = 800
CHECKER_OUTPUT = 150
REWRITE_OUTPUT = 150
SENTENCES = 4
CITED = 2
SENTENCE = "x" * 150
# A control character takes the most room once it is escaped twice.
LONGEST = "\x01" * MAX_SENTENCE_CHARS


@dataclass(frozen=True)
class Estimate:
    calls: int
    likely_usd: float
    # What the budget guard would set aside if every reply were as long as we allow. A call that
    # fails on the server is sent again and sets its share aside again. That isn't counted here,
    # and the cap still holds.
    most_usd: float


def estimate(
    asked: Sequence[Found], config: AnswerConfig, saved: DiskCache | None = None
) -> Estimate:
    """What new replies would cost. `saved` holds the ones that are already paid for."""
    first: list[Found] = []
    again: list[Found] = []
    for found in asked:
        close = found.passages and found.confidence >= config.min_confidence
        write = build_request(**answer.request(config.writer, found.query, found.passages))
        reply = saved.get(write) if saved and close else None
        if close and not reply:
            first.append(found)
        # Not known yet counts as no answer, so the price is too high and not too low.
        if config.second_try and not (reply and reply.parsed and reply.parsed["can_answer"]):
            again.append(found)
    one, two = _writing(first, config), _writing(again, config)
    if not config.second_try:
        return one
    # The second search hasn't run, so its passages count as if they were as long as the first ones.
    asks = [
        build_request(**rewrite.request(config.second_try, rewrite.SECOND_TRY, f.query))
        for f in again
    ]
    price = PRICES[config.second_try.name]
    return Estimate(
        one.calls + two.calls + len(asks),
        one.likely_usd + two.likely_usd + sum(price.cost(_tokens(a), REWRITE_OUTPUT) for a in asks),
        one.most_usd + two.most_usd + sum(map(most_usd, asks)),
    )


def _writing(asked: Sequence[Found], config: AnswerConfig) -> Estimate:
    likely = most = 0.0
    for found in asked:
        write = build_request(**answer.request(config.writer, found.query, found.passages))
        check = build_request(
            **verify.request(config.checker, SENTENCE, found.passages[:CITED]),
        )
        worst = build_request(**verify.request(config.checker, LONGEST, found.passages))
        likely += PRICES[config.writer.name].cost(_tokens(write), WRITER_OUTPUT)
        likely += SENTENCES * PRICES[config.checker.name].cost(_tokens(check), CHECKER_OUTPUT)
        most += most_usd(write) + MAX_SENTENCES * most_usd(worst)
    return Estimate(len(asked) * (1 + SENTENCES), likely, most)


class DryRun:
    """Implements `LLMClient` without sending anything. Adds up what each call would cost.

    Every reply is unusable, so a stage does what it does when a real one fails: it goes on
    unchanged. The number of calls is therefore exact, and their prompts have the right size.
    """

    # A short query or a list of 20 numbers. The first paid runs averaged 148 and 85.
    OUTPUT = 150

    def __init__(self, saved: DiskCache | None = None) -> None:
        """Replies in `saved` are paid for, so they are used and not counted."""
        self._saved = saved
        self.calls = 0
        self.likely_usd = self.most_usd = 0.0
        self._lock = threading.Lock()

    def complete(self, **kwargs: Any) -> LLMResponse:
        request = build_request(**kwargs)
        if self._saved and (reply := self._saved.get(request)):
            return reply.model_copy(update={"cache_hit": True})
        with self._lock:
            self.calls += 1
            self.likely_usd += PRICES[request["model"]].cost(_tokens(request), self.OUTPUT)
            self.most_usd += most_usd(request)
        return LLMResponse(
            text="",
            model_id=request["model"],
            stop_reason="dry_run",
            input_tokens=0,
            output_tokens=0,
            cost_usd=0,
        )


def _tokens(request: dict[str, object]) -> int:
    return int(request_bytes(request) / BYTES_PER_TOKEN)
