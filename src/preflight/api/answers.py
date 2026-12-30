"""Connects the answer writer to the web API."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Protocol

from preflight.api.models import AnswerResponse, PassageView, SentenceView
from preflight.config import AnswerConfig
from preflight.generate.answerer import Answerer, Found
from preflight.llm.budget import CAP_VARIABLE, Budget
from preflight.llm.client import AnthropicClient, NotSignedIn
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
    if float(os.environ.get(CAP_VARIABLE) or 0) <= 0:
        log.info("answers are off: there is no budget")
        return None
    config = AnswerConfig.from_yaml(CONFIG)
    if config.second_try:
        raise ValueError("the app doesn't search twice, so its config must not ask for it")
    budget = Budget.from_env()
    if budget.spent() >= budget.cap_usd:
        log.info("answers are off: the budget is $%.2f", budget.cap_usd)
        return None
    try:
        client = AnthropicClient.from_env()
    except ImportError:
        log.warning("answers are off: install the llm extra")
        return None
    except NotSignedIn as error:
        log.warning("answers are off: %s", error)
        return None
    return Answerer(client, config, TraceStore(TRACES))


def view(trace: Trace, passages: Mapping[str, PassageView], *, done: bool) -> AnswerResponse:
    """The answer with its sources numbered 1, 2, 3 in the order a reader meets them."""
    assert trace.outcome is not None
    outcome = trace.outcome
    sentences = trace.answer.sentences if trace.answer else []
    if trace.answer_config and trace.answer_config.unsupported == "drop":
        kept = [s for s in sentences if s.support != "unsupported"]
        if sentences and not kept:
            # Nothing in it held up, which to a reader is the same as finding no answer.
            outcome, done = "not_covered", True
        sentences = kept
    cited = list(dict.fromkeys(c for s in sentences for c in s.citations))
    number = {passage_id: n for n, passage_id in enumerate(cited, start=1)}
    return AnswerResponse(
        outcome=outcome,
        done=done,
        sentences=[
            SentenceView(text=s.text, sources=[number[c] for c in s.citations], support=s.support)
            for s in sentences
        ],
        sources=[passages[c] for c in cited],
        trace_id=trace.trace_id,
    )
