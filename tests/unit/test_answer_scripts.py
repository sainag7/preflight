"""The batch run must not spend by accident, and the labeling page must not give verdicts away."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from preflight.api.answers import CONFIG
from preflight.config import AnswerConfig
from preflight.eval.grounding import summarize
from preflight.generate import answer
from preflight.generate.answer import MAX_SENTENCE_CHARS, MAX_SENTENCES
from preflight.generate.answerer import Answerer
from preflight.llm.budget import Budget
from preflight.llm.cache import DiskCache
from preflight.llm.client import AnthropicClient, build_request
from preflight.llm.estimate import estimate
from preflight.manifest import RunStart
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore
from scripts import write_answers
from tests.fakes import ScriptedLLM, reply
from tests.unit.test_answerer import config, found, judged, run, written

START = RunStart(datetime(2026, 1, 1, tzinfo=UTC), "a" * 40, git_dirty=False)


@pytest.fixture
def traces(tmp_path: Path) -> list[Trace]:
    good = ScriptedLLM(writer=[written(("A.", [1]), ("B.", [2]))], checker=[judged(True)])
    mixed = ScriptedLLM(writer=[written(("A.", [1]), ("B.", []))], checker=[judged(True)])
    return [
        run(tmp_path, good),
        run(tmp_path, mixed),
        run(tmp_path, ScriptedLLM(writer=[written(can_answer=False)])),
        run(tmp_path, ScriptedLLM(writer=[TimeoutError()])),
    ]


def test_grounding_counts_sentences_and_answers(traces: list[Trace]) -> None:
    out = summarize(traces)
    assert out["outcomes"] == {"answered": 2, "not_covered": 1, "failed": 1}
    assert (out["sentences_supported"], out["answers_fully_supported"]) == (0.75, 0.5)
    assert "not been compared with human labels" in out["caveat"]


def test_an_unchecked_sentence_is_not_counted_as_supported(tmp_path: Path) -> None:
    llm = ScriptedLLM(writer=[written(("A.", [1]))], checker=[TimeoutError()])
    assert summarize([run(tmp_path, llm)])["sentences_supported"] == 0.0


def test_no_answers_gives_no_share(traces: list[Trace]) -> None:
    out = summarize(traces[2:])
    assert (out["sentences_supported"], out["answers_fully_supported"]) == (None, None)


def test_the_estimate_grows_with_the_questions_and_stays_under_the_most() -> None:
    real = config(writer={"name": "claude-sonnet-5-6", "max_tokens": 4000, "effort": "low"})
    real = real.model_copy(
        update={"checker": real.checker.model_copy(update={"name": "claude-haiku-5-5"})}
    )
    one, ten = estimate([found()], real), estimate([found()] * 10, real)
    assert 0 < one.likely_usd < one.most_usd
    assert ten.most_usd == pytest.approx(10 * one.most_usd)


def test_no_answer_can_reserve_more_than_the_estimate(tmp_path: Path) -> None:
    """The real client and budget, with a model that uses every allowance in the worst way."""
    real = AnswerConfig.from_yaml(CONFIG)
    rows = [{"text": "\x01" * MAX_SENTENCE_CHARS, "sources": [1, 2]}] * 50

    def create(**request: Any) -> Any:
        writing = request["model"] == real.writer.name
        body = {"can_answer": True, "sentences": rows} if writing else {"nothing": "useful"}
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(body))],
            usage=SimpleNamespace(input_tokens=0, output_tokens=0),
            model=request["model"],
            stop_reason="end_turn",
        )

    class Counting(Budget):
        def reserve(self, most_usd: float) -> str:
            reserved.append(most_usd)
            return super().reserve(most_usd)

    reserved: list[float] = []
    client = AnthropicClient(create, Counting(9.0, tmp_path / "l"), DiskCache(tmp_path / "c"))
    asked = found(confidence=9.0)
    answerer = Answerer(client, real, TraceStore(tmp_path / "t.sqlite"))
    answerer.check(answerer.write(asked))
    assert len(reserved) >= 2
    # Same sentences, so later checks may come from the cache. Count them all.
    most = reserved[0] + MAX_SENTENCES * max(reserved[1:])
    assert most <= estimate([asked], real).most_usd * 1.000001


def test_nothing_to_ask_costs_nothing() -> None:
    real = AnswerConfig.from_yaml(CONFIG)
    assert estimate([], real).most_usd == 0


class FakeService:
    def prepare(self, text: str, n: int) -> Any:
        class Ready:
            pass

        ready = Ready()
        near = found(confidence=0.0 if text == "Far off?" else 5.0)
        ready.found = dataclasses.replace(near, query=text)  # pyright: ignore[reportAttributeAccessIssue]
        return ready


@pytest.fixture
def batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Everything around the batch script replaced, with a client that must not be built."""
    questions = tmp_path / "q.txt"
    questions.write_text("One?\nTwo?\nFar off?\n")
    monkeypatch.setenv("PREFLIGHT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("preflight.llm.budget.DATA_DIR", tmp_path)
    monkeypatch.setattr(write_answers.SearchService, "load", lambda _: FakeService())
    monkeypatch.setattr(write_answers, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(write_answers, "DATA_DIR", tmp_path)
    monkeypatch.setattr(write_answers, "TRACES", tmp_path / "t.sqlite")
    return ["--questions", str(questions)]


def _client(monkeypatch: pytest.MonkeyPatch, llm: Any) -> None:
    def build() -> Any:
        if llm is None:
            raise AssertionError("a client was built")
        return llm

    monkeypatch.setattr(write_answers.AnthropicClient, "from_env", build)


def test_nothing_is_sent_without_a_confirmation_or_a_budget(
    batch: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _client(monkeypatch, None)
    monkeypatch.setattr(write_answers.RunStart, "capture", lambda: START)
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    assert write_answers.main(batch) == 0
    out = capsys.readouterr().out
    assert "Nothing was sent" in out
    # The question without a close source reaches no model, so it isn't in the price.
    assert "3 questions, 1 without a close enough source\nabout 10 calls" in out
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "0")
    assert write_answers.main([*batch, "--confirm-spend"]) == 1


def test_a_confirmed_run_saves_traces_and_a_summary(
    batch: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = {"can_answer": True, "sentences": [{"text": "A.", "sources": [1]}]}
    llm = ScriptedLLM(**{"claude-sonnet-5-6": [reply(row)], "claude-haiku-5-5": [judged(True)]})
    _client(monkeypatch, llm)
    monkeypatch.setattr(write_answers.RunStart, "capture", lambda: START)
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    assert write_answers.main([*batch, "--confirm-spend"]) == 0
    (saved,) = (tmp_path / "out").iterdir()
    out = json.loads(saved.read_text())
    assert [r["outcome"] for r in out["rows"]] == ["answered", "answered", "no_match"]
    assert out["summary"]["sentences_supported"] == 1.0
    assert {t.question_id for t in TraceStore(tmp_path / "t.sqlite")} == {
        "q-001",
        "q-002",
        "q-003",
    }


def test_uncommitted_code_cannot_spend(batch: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _client(monkeypatch, None)
    dirty = dataclasses.replace(START, git_dirty=True)
    monkeypatch.setattr(write_answers.RunStart, "capture", lambda: dirty)
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    with pytest.raises(SystemExit):
        write_answers.main([*batch, "--confirm-spend"])


def test_a_second_try_is_run_and_recorded(
    batch: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = {"can_answer": True, "sentences": [{"text": "A.", "sources": [1]}]}
    both = reply({"query": "preload", "reason": "because", "supported": True})
    llm = ScriptedLLM(**{"claude-sonnet-5-6": [reply(row)], "claude-haiku-5-5": [both]})
    _client(monkeypatch, llm)
    monkeypatch.setattr(write_answers.RunStart, "capture", lambda: START)
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    config = str(CONFIG.with_name("second_try.yaml"))
    assert write_answers.main([*batch, "--config", config, "--confirm-spend"]) == 0
    (saved,) = (tmp_path / "out").iterdir()
    rows = json.loads(saved.read_text())["rows"]
    assert [r["outcome"] for r in rows] == ["answered"] * 3
    assert [r.get("searched_for") for r in rows] == [None, None, "preload"]
    # Each row is about its own question.
    traces = {t.trace_id: t for t in TraceStore(tmp_path / "t.sqlite")}
    asked = [(r["question_id"], traces[r["trace_id"]].query) for r in rows]
    assert asked == [("q-001", "One?"), ("q-002", "Two?"), ("q-003", "Far off?")]


def test_the_price_leaves_out_saved_answers(
    batch: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.setattr(write_answers.RunStart, "capture", lambda: START)
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    real = AnswerConfig.from_yaml(CONFIG)
    request = build_request(**answer.request(real.writer, "One?", found().passages))
    DiskCache(tmp_path / "llm" / "cache").put(request, reply({"can_answer": True}))
    assert write_answers.main(batch) == 0
    assert "about 5 calls" in capsys.readouterr().out
