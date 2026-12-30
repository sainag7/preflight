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
from preflight.eval.questions import Question
from preflight.generate.answer import MAX_SENTENCE_CHARS, MAX_SENTENCES
from preflight.generate.answerer import Answerer
from preflight.llm.budget import Budget
from preflight.llm.cache import DiskCache
from preflight.llm.client import AnthropicClient
from preflight.llm.estimate import estimate
from preflight.manifest import RunStart
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore
from scripts import export_traces, write_answers
from scripts.export_traces import choose, page, to_label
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


def test_labelers_never_see_the_machines_verdict(traces: list[Trace]) -> None:
    text = page([to_label(t) for t in traces[:2]])
    for word in ("because", '"support"', "unsupported", "confidence"):
        assert word not in text
    assert to_label(traces[0])["sentences"][1] == {"text": "B.", "sources": [2]}


def test_a_passage_cannot_break_out_of_the_page(traces: list[Trace]) -> None:
    row = to_label(traces[0]) | {"question": "</script><script>alert(1)</script>"}
    text = page([row])
    assert text.count("</script>") == 1
    body = text.split("const TRACES = ", 1)[1].split(";\n", 1)[0]
    assert json.loads(body) == [row]


def test_only_the_newest_finished_answer_to_a_question_is_labeled(tmp_path: Path) -> None:
    store = TraceStore(tmp_path / "t.sqlite")

    def ask(qid: str, by: Any, response: Any, check: bool = True) -> Trace:
        llm = ScriptedLLM(writer=[response], checker=[judged(True)])
        answerer = Answerer(llm, config(), store)
        trace = answerer.write(found(), Question(question_id=qid, text="q", written_by=by))
        return answerer.check(trace) if check else trace

    ask("q1", "people", written(("Old.", [1])))
    new = ask("q1", "people", written(("New.", [1])))
    ask("q2", "people", TimeoutError())
    # The reader left, or the server stopped, before the check.
    ask("q4", "people", written(("Not checked yet.", [1])), check=False)
    ask("q3", "ai", written(("Not a person's.", [1])))
    assert choose(store, "people", 100) == [new]


@pytest.mark.parametrize("field", ["answer_version", "search_config", "corpus_revision"])
def test_answers_from_two_versions_are_not_mixed(traces: list[Trace], field: str) -> None:
    other = traces[1].model_copy(update={field: "b" * 64, "question_id": "q9"})
    with pytest.raises(ValueError, match="2 versions"):
        choose([traces[0], other], None, 100)


def test_new_questions_hardly_change_who_is_chosen(traces: list[Trace]) -> None:
    many = [traces[0].model_copy(update={"question_id": f"q{n:03d}"}) for n in range(151)]
    before = [t.question_id for t in choose(many[:150], None, 100)]
    after = [t.question_id for t in choose(many, None, 100)]
    assert len(set(before) - set(after)) <= 1
    # A mix of early and late questions, not the first hundred.
    assert before != sorted(q for q in before if q)
    assert set(before) != {f"q{n:03d}" for n in range(100)}


def test_export_writes_the_page_and_the_traces(tmp_path: Path, traces: list[Trace]) -> None:
    assert export_traces.main(["--traces", str(tmp_path / "t.sqlite")]) == 0
    assert (tmp_path / "label.html").exists()
    # The four share a question, and the newest finished one is kept.
    (line,) = (tmp_path / "traces.jsonl").read_text().splitlines()
    assert Trace.model_validate_json(line) == traces[2]
    assert export_traces.main(["--traces", str(tmp_path / "none.sqlite")]) == 1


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
        ready.found = found(confidence=0.0 if text == "Far off?" else 5.0)  # pyright: ignore[reportAttributeAccessIssue]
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


def test_a_second_round_shows_a_fixed_sample_and_nothing_of_the_first(
    tmp_path: Path, traces: list[Trace], monkeypatch: pytest.MonkeyPatch
) -> None:
    def many(n: int, kind: Trace, stem: str) -> list[Trace]:
        return [
            kind.model_copy(update={"question_id": f"{stem}{i}", "trace_id": f"{stem}{i}"})
            for i in range(n)
        ]

    answered, refused = many(30, traces[0], "a"), many(20, traces[2], "r")
    covered = {f"r{i}" for i in range(10)}
    picked = export_traces.choose_again([*answered, *refused], covered)
    assert [t.outcome for t in picked].count("answered") == 14
    assert {t.question_id for t in picked if t.outcome != "answered"} < covered
    assert len(picked) == 20
    # The order of the input doesn't matter, so the page can be made again.
    assert export_traces.choose_again([*refused, *answered][::-1], covered) == picked
    text = page([to_label(t) for t in picked], "again")
    # The browser keeps each round apart, or the first verdicts would show up here.
    assert 'const ROUND = "again"' in text
    assert "preflight-label-" not in text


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


def test_new_answers_are_mixed_with_repeats_and_nothing_says_which(
    tmp_path: Path, traces: list[Trace], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second batch repeats the first batch's answers from saved replies, under new IDs."""
    old, refused = traces[0], traces[2]
    repeated = old.model_copy(update={"trace_id": "repeated"})
    # The same words as the old answer, but to another question.
    change = {"trace_id": "new", "query": "How tight?", "searched_for": "bolt preload"}
    new = traces[1].model_copy(update=change)
    other = traces[1].model_copy(update={"trace_id": "not asked for", "query": "Another?"})
    store = TraceStore(tmp_path / "new.sqlite")
    for trace in (old, refused, repeated, new, other):
        store.save(trace)
    labels, results = tmp_path / "labels.jsonl", tmp_path / "results.json"
    labels.write_text(json.dumps({"trace_id": old.trace_id}) + "\n")
    rows = [{"trace_id": t.trace_id} for t in (refused, repeated, new)]
    results.write_text(json.dumps({"rows": rows}))
    monkeypatch.setattr(export_traces, "LABELS", labels)
    args = ["--traces", str(tmp_path / "new.sqlite"), "--new-from", str(results)]
    assert export_traces.main(args) == 0
    text = (tmp_path / "label_again.html").read_text()
    shown = json.loads(text.split("const TRACES = ", 1)[1].split(";\n", 1)[0])
    # The old answer once, to label again, and not a second time under its new ID.
    assert {row["trace_id"] for row in shown} == {old.trace_id, "new"}
    assert len(shown) == 2
    # Knowing that an answer needed a second search could sway the label.
    assert "searched_for" not in text
    assert "bolt preload" not in text
