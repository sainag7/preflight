"""What a batch of answers would cost, worked out before anything is spent."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from preflight.config import AnswerConfig
from preflight.generate import answer, verify
from preflight.generate.answerer import Found
from preflight.llm.budget import PRICES
from preflight.llm.client import OVERHEAD_TOKENS

# Guesses, to be replaced by real usage after the first paid run. English is about 3.5 bytes a
# token on these models, and thinking counts as output.
BYTES_PER_TOKEN = 3.5
WRITER_OUTPUT = 800
CHECKER_OUTPUT = 200
SENTENCES = 4
CITED = 2
MOST_SENTENCES = 6


@dataclass(frozen=True)
class Estimate:
    questions: int
    calls: int
    likely_usd: float
    # What the budget guard would set aside, if every reply were as long as we allow.
    most_usd: float


def estimate(asked: Sequence[Found], config: AnswerConfig) -> Estimate:
    """`asked` holds only the questions that would reach a model."""
    writer, checker = PRICES[config.writer.name], PRICES[config.checker.name]
    likely = most = 0.0
    for found in asked:
        written = _bytes(answer.SYSTEM, answer.SCHEMA, answer.prompt(found.query, found.passages))
        each = written / max(1, len(found.passages))
        rules = _bytes(verify.SYSTEM, verify.SCHEMA)
        likely += writer.cost(int(written / BYTES_PER_TOKEN), WRITER_OUTPUT)
        likely += SENTENCES * checker.cost(
            int((rules + CITED * each) / BYTES_PER_TOKEN), CHECKER_OUTPUT
        )
        most += writer.cost(written + OVERHEAD_TOKENS, config.writer.max_tokens)
        most += MOST_SENTENCES * checker.cost(
            rules + written + OVERHEAD_TOKENS, config.checker.max_tokens
        )
    return Estimate(len(asked), len(asked) * (1 + SENTENCES), round(likely, 2), round(most, 2))


def _bytes(*parts: object) -> int:
    return sum(len(p.encode() if isinstance(p, str) else json.dumps(p).encode()) for p in parts)
