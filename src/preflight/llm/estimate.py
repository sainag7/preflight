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
from preflight.llm.client import build_request, most_usd, request_bytes
from preflight.schemas import LLMResponse

# From the first paid runs, 2026-12-30, rounded towards a higher price. Real requests averaged 2.5
# to 2.8 bytes a token, and thinking counts as output.
BYTES_PER_TOKEN = 2.5
WRITER_OUTPUT = 800
CHECKER_OUTPUT = 150
SENTENCES = 4
CITED = 2
SENTENCE = "x" * 150
# A control character takes the most room once it is escaped twice.
LONGEST = "\x01" * MAX_SENTENCE_CHARS


@dataclass(frozen=True)
class Estimate:
    questions: int
    calls: int
    likely_usd: float
    # What the budget guard would set aside if every reply were as long as we allow. A call that
    # fails on the server is sent again and sets its share aside again. That isn't counted here,
    # and the cap still holds.
    most_usd: float


def estimate(asked: Sequence[Found], config: AnswerConfig) -> Estimate:
    """`asked` holds only the questions that would reach a model."""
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
    return Estimate(len(asked), len(asked) * (1 + SENTENCES), likely, most)


class DryRun:
    """Implements `LLMClient` without sending anything. Adds up what each call would cost.

    Every reply is unusable, so a stage does what it does when a real one fails: it goes on
    unchanged. The number of calls is therefore exact, and their prompts have the right size.
    """

    # A short query or a list of 20 numbers. The first paid runs averaged 148 and 85.
    OUTPUT = 150

    def __init__(self) -> None:
        self.calls = 0
        self.likely_usd = self.most_usd = 0.0
        self._lock = threading.Lock()

    def complete(self, **kwargs: Any) -> LLMResponse:
        request = build_request(**kwargs)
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
