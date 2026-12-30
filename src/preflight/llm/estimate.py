"""What a batch of answers would cost, worked out before anything is spent."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from preflight.config import AnswerConfig
from preflight.generate import answer, verify
from preflight.generate.answer import MAX_SENTENCE_CHARS, MAX_SENTENCES
from preflight.generate.answerer import Found
from preflight.llm.budget import PRICES
from preflight.llm.client import build_request, most_usd, request_bytes

# Guesses, to be replaced by real usage after the first paid run. English is about 3.5 bytes a
# token on these models, and thinking counts as output.
BYTES_PER_TOKEN = 3.5
WRITER_OUTPUT = 800
CHECKER_OUTPUT = 200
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


def _tokens(request: dict[str, object]) -> int:
    return int(request_bytes(request) / BYTES_PER_TOKEN)
