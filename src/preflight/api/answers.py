"""Connects the answer writer to the web API."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol

from preflight.api.models import AnswerResponse, PassageView, SentenceView
from preflight.config import AnswerConfig
from preflight.generate.answerer import Answerer, Found
from preflight.llm.budget import Budget
from preflight.llm.client import AnthropicClient
from preflight.paths import REPO_ROOT, TRACES
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore

CONFIG = REPO_ROOT / "configs" / "answers" / "default.yaml"

log = logging.getLogger(__name__)


class Writer(Protocol):
    config: AnswerConfig

    def write(self, found: Found) -> Trace: ...

    def check(self, trace: Trace) -> Trace: ...


def load_writer() -> Writer | None:
    """None if answers can't be paid for, so the site doesn't offer what would only fail."""
    budget = Budget.from_env()
    if budget.spent() >= budget.cap_usd:
        log.info("answers are off: the budget is $%.2f", budget.cap_usd)
        return None
    try:
        client = AnthropicClient.from_env()
    except ImportError:
        log.warning("answers are off: install the llm extra")
        return None
    return Answerer(client, AnswerConfig.from_yaml(CONFIG), TraceStore(TRACES))


def view(trace: Trace, passages: Mapping[str, PassageView], *, done: bool) -> AnswerResponse:
    """The answer with its sources numbered 1, 2, 3 in the order a reader meets them."""
    assert trace.outcome is not None
    sentences = trace.answer.sentences if trace.answer else []
    cited = list(dict.fromkeys(c for s in sentences for c in s.citations))
    number = {passage_id: n for n, passage_id in enumerate(cited, start=1)}
    return AnswerResponse(
        outcome=trace.outcome,
        done=done,
        sentences=[
            SentenceView(text=s.text, sources=[number[c] for c in s.citations], support=s.support)
            for s in sentences
        ],
        sources=[passages[c] for c in cited],
        trace_id=trace.trace_id,
    )
