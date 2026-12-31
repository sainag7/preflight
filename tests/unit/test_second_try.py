"""The second search helps only questions without an answer, and never makes a result worse."""

from __future__ import annotations

import dataclasses
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from preflight.api import answers
from preflight.api.answers import CONFIG
from preflight.config import AnswerConfig, ModelConfig
from preflight.eval.questions import Question
from preflight.generate import answer
from preflight.generate.answerer import Answerer, Found, version
from preflight.generate.second_try import SecondTry
from preflight.llm.budget import BudgetExceeded
from preflight.llm.cache import DiskCache
from preflight.llm.client import build_request
from preflight.llm.estimate import DryRun, estimate
from preflight.retrieve.rewrite import SECOND_TRY, LLMRewriter
from preflight.schemas import LLMResponse, Query
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore
from tests.fakes import ScriptedLLM, reply
from tests.unit.test_answerer import config, found, judged, written

REWORDER = ModelConfig(name="reworder", max_tokens=50, effort="low")
WORDS = reply({"query": "bolt preload"}, cost=0.1)
GOOD = written(("The bolt failed at 5 kN.", [1]))
SECOND = CONFIG.with_name("second_try.yaml")


class Setup:
    """Runs first and second tries with a scripted model and a search that returns `score`."""

    def __init__(self, tmp_path: Path, score: float = 5.0, **replies: Any) -> None:
        self.llm = ScriptedLLM(**({"checker": [judged(True)], "reworder": [WORDS]} | replies))
        self.searched: list[str] = []
        self.threads: set[int] = set()
        self.store = TraceStore(tmp_path / "t.sqlite")
        self._score = score
        self._answerer = Answerer(self.llm, config(min_confidence=1.9), self.store)

    def search(self, words: str) -> Found:
        self.searched.append(words)
        self.threads.add(threading.get_ident())
        return dataclasses.replace(found(self._score), query=words)

    def run(self, *confidences: float) -> tuple[list[Trace], list[Trace]]:
        asked = []
        for n, c in enumerate(confidences):
            q = Question(question_id=f"q{n}", text="Why did it break?", written_by="ai")
            asked.append((q, self._answerer.check(self._answerer.write(found(c), q))))
        again = SecondTry(self._answerer, self.llm, REWORDER, self.search)
        return [t for _, t in asked], again.run(asked)


def test_a_refused_question_is_searched_again_and_answered(tmp_path: Path) -> None:
    s = Setup(tmp_path, writer=[GOOD])
    (first,), (second,) = s.run(1.0)
    assert (first.outcome, second.outcome) == ("no_match", "answered")
    assert s.searched == ["bolt preload"]
    assert (second.searched_for, second.question_id) == ("bolt preload", "q0")
    # The writer and the reader see the question as it was asked.
    assert second.query == "Why did it break?"
    (asked,) = [c for c in s.llm.calls if c["model"] == "writer"]
    assert "bolt preload" not in asked["prompt"]
    assert "Why did it break?" in asked["prompt"]
    # The rewording is part of what this answer cost.
    assert second.cost_usd == pytest.approx(0.1 + 0.01 + 0.001)
    assert second.is_checked
    assert second in list(s.store)


def test_an_answered_question_is_left_alone(tmp_path: Path) -> None:
    s = Setup(tmp_path, writer=[GOOD])
    first, second = s.run(3.0)
    assert first == second
    assert s.searched == []
    assert "reworder" not in {c["model"] for c in s.llm.calls}


def test_the_writer_can_refuse_and_then_answer(tmp_path: Path) -> None:
    s = Setup(tmp_path, writer=[written(can_answer=False), GOOD])
    first, second = s.run(3.0)
    assert (first[0].outcome, second[0].outcome) == ("not_covered", "answered")


def test_the_same_score_is_needed_the_second_time(tmp_path: Path) -> None:
    s = Setup(tmp_path, score=1.8, writer=[GOOD])
    _, (second,) = s.run(1.0)
    assert (second.outcome, second.confidence) == ("no_match", 1.8)
    assert "writer" not in {c["model"] for c in s.llm.calls}


def test_a_refusal_by_the_model_is_not_worked_around(tmp_path: Path) -> None:
    s = Setup(tmp_path, writer=[reply(None, "refusal")])
    first, second = s.run(3.0)
    assert first[0].outcome == "declined"
    assert first == second
    assert s.searched == []


@pytest.mark.parametrize("bad", [TimeoutError(), BudgetExceeded("cap"), reply(None, "max_tokens")])
def test_without_a_rewording_the_first_result_stands(tmp_path: Path, bad: Any) -> None:
    s = Setup(tmp_path, writer=[GOOD], reworder=[bad])
    first, second = s.run(1.0)
    assert first == second
    assert s.searched == []


@pytest.mark.parametrize("bad", [TimeoutError(), BudgetExceeded("cap")])
def test_a_failed_second_try_does_not_replace_a_refusal(tmp_path: Path, bad: Any) -> None:
    first, second = Setup(tmp_path, writer=[bad]).run(1.0)
    assert first == second
    assert second[0].outcome == "no_match"


def test_many_questions_keep_their_order_and_search_on_one_thread(tmp_path: Path) -> None:
    s = Setup(tmp_path, writer=[GOOD])
    first, second = s.run(1.0, 3.0, 0.5, 3.0, 1.2, 1.1, 0.1)
    assert [t.question_id for t in second] == [f"q{n}" for n in range(7)]
    assert {t.outcome for t in second} == {"answered"}
    assert [second[n] == first[n] for n in range(7)] == [n in (1, 3) for n in range(7)]
    assert s.threads == {threading.get_ident()}


class ByQuestion(ScriptedLLM):
    """Rewords question 3 as "words 3", whichever thread asks first."""

    def complete(self, *, model: str, prompt: str, **rest: Any) -> LLMResponse:
        if model != "reworder":
            return super().complete(model=model, prompt=prompt, **rest)
        (number,) = re.findall(r"question (\d)", prompt)
        return reply({"query": f"words {number}"})


def _ask_three(tmp_path: Path, search: Callable[[str], Found]) -> list[Trace]:
    llm = ByQuestion(checker=[judged(True)], writer=[GOOD])
    answerer = Answerer(llm, config(min_confidence=1.9), TraceStore(tmp_path / "t.sqlite"))
    asked = []
    for n in range(3):
        q = Question(question_id=f"q{n}", text=f"question {n}", written_by="ai")
        asked.append((q, answerer.write(dataclasses.replace(found(1.0), query=q.text), q)))
    return SecondTry(answerer, llm, REWORDER, search).run(asked)


def test_each_question_is_searched_with_its_own_rewording(tmp_path: Path) -> None:
    out = _ask_three(tmp_path, lambda words: dataclasses.replace(found(5.0), query=words))
    got = [(t.question_id, t.query, t.searched_for, t.outcome) for t in out]
    assert got == [(f"q{n}", f"question {n}", f"words {n}", "answered") for n in range(3)]


def test_one_broken_search_does_not_lose_the_other_answers(tmp_path: Path) -> None:
    def search(words: str) -> Found:
        if words == "words 1":
            raise RuntimeError("the index is gone")
        return found(5.0)

    out = _ask_three(tmp_path, search)
    assert [t.outcome for t in out] == ["answered", "no_match", "answered"]


def test_answers_written_before_the_second_try_keep_their_version() -> None:
    """The committed answers carry this version. Another one would mean another system."""
    one, two = AnswerConfig.from_yaml(CONFIG), AnswerConfig.from_yaml(SECOND)
    assert version(one) == "8ef71d30f46e6445"
    assert version(two) != version(one)
    changed = {"id", "second_try"}
    assert one.model_dump(exclude=changed) == two.model_dump(exclude=changed)


def test_the_app_refuses_a_config_that_it_cannot_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    monkeypatch.setattr(answers, "CONFIG", SECOND)
    with pytest.raises(ValueError, match="search twice"):
        answers.load_writer()


def _save(cache: DiskCache, real: AnswerConfig, where: Found, can_answer: bool) -> None:
    request = build_request(**answer.request(real.writer, where.query, where.passages))
    cache.put(request, reply({"can_answer": can_answer, "sentences": []}))


def test_the_price_leaves_out_what_is_paid_for(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    one, two = AnswerConfig.from_yaml(CONFIG), AnswerConfig.from_yaml(SECOND)
    near, far = found(5.0), found(0.0)
    assert estimate([near], one, cache).calls == 5
    # Nothing saved yet: a first try, and perhaps a second one.
    assert estimate([near], two, cache).calls == 5 + 6
    _save(cache, one, near, can_answer=True)
    assert estimate([near], one, cache).calls == 0
    assert estimate([near], two, cache).calls == 0
    assert estimate([near, far], two, cache).calls == 6
    _save(cache, one, near, can_answer=False)
    priced = estimate([near], two, cache)
    assert priced.calls == 6
    assert 0 < priced.likely_usd < priced.most_usd


def test_the_price_of_a_second_try_covers_the_rewording_and_the_answer() -> None:
    one, two = AnswerConfig.from_yaml(CONFIG), AnswerConfig.from_yaml(SECOND)
    assert two.second_try
    # Too far off for a first answer, so all of this is the second try.
    priced, answer_alone = estimate([found(0.0)], two), estimate([found(5.0)], one)
    ask = Query(query_id="again", text=found().query, qtype="user")
    LLMRewriter(dry := DryRun(), two.second_try, SECOND_TRY).ask(ask)
    assert dry.calls == 1
    assert priced.likely_usd == pytest.approx(answer_alone.likely_usd + dry.likely_usd)
    assert priced.most_usd == pytest.approx(answer_alone.most_usd + dry.most_usd)


def test_a_dry_run_uses_saved_replies_and_does_not_count_them(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    ask: dict[str, Any] = {"model": "claude-haiku-5-5", "prompt": "a", "max_tokens": 10}
    cache.put(build_request(**ask), WORDS)
    dry = DryRun(cache)
    assert dry.complete(**ask).parsed == WORDS.parsed
    assert dry.calls == 0
    assert dry.complete(**(ask | {"prompt": "b"})).parsed is None
    assert dry.calls == 1
