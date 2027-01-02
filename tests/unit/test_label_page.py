"""The labeling page must not give verdicts away, and must keep the two rounds apart."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from preflight.eval.questions import Question
from preflight.generate.answerer import Answerer
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore
from scripts import export_traces, failure_tables
from scripts.export_traces import choose, page, to_label
from tests.fakes import ScriptedLLM
from tests.unit.test_answerer import config, found, judged, run, written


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


def test_another_set_of_questions_gets_its_own_page(tmp_path: Path, traces: list[Trace]) -> None:
    """Or the new labels file would repeat every label this browser ever saved."""
    args = ["--traces", str(tmp_path / "t.sqlite")]
    assert export_traces.main(args) == 0
    first = (tmp_path / "label.html").read_text()
    assert export_traces.main([*args, "--round", "cat45"]) == 0
    assert 'const ROUND = "cat45"' in (tmp_path / "label_cat45.html").read_text()
    assert (tmp_path / "traces_cat45.jsonl").exists()
    assert (tmp_path / "label.html").read_text() == first
    for name in ("again", "label-x", "../x", ""):
        with pytest.raises(SystemExit):
            export_traces.main([*args, "--round", name])
    with pytest.raises(SystemExit):
        export_traces.main([*args, "--round", "cat45", "--new-from", "a.json"])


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


def test_the_page_holds_only_what_a_labeler_may_see(traces: list[Trace]) -> None:
    """A new field could say that an answer needed a second search."""
    row = to_label(traces[0].model_copy(update={"searched_for": "bolt preload"}))
    fields = {"trace_id", "question_id", "question", "outcome", "sentences", "passages"}
    assert set(row) == fields
    assert set(row["passages"][0]) == {"source", "text", "url"}


def test_the_second_page_is_mixed_and_keeps_its_own_labels(
    tmp_path: Path, traces: list[Trace], monkeypatch: pytest.MonkeyPatch
) -> None:
    def made(n: int, round_: str) -> Trace:
        ids = {"trace_id": f"{round_}{n}", "question_id": f"{round_}{n}", "query": f"{round_} {n}?"}
        return traces[0].model_copy(update=ids)

    store = TraceStore(tmp_path / "both.sqlite")
    old, new = [made(n, "old") for n in range(14)], [made(n, "new") for n in range(9)]
    for trace in (*old, *new):
        store.save(trace)
    labels, results = tmp_path / "labels.jsonl", tmp_path / "results.json"
    labels.write_text("".join(json.dumps({"trace_id": t.trace_id}) + "\n" for t in old))
    results.write_text(json.dumps({"rows": [{"trace_id": t.trace_id} for t in new]}))
    monkeypatch.setattr(export_traces, "LABELS", labels)
    args = ["--traces", str(tmp_path / "both.sqlite"), "--new-from", str(results)]
    assert export_traces.main(args) == 0
    text = (tmp_path / "label_again.html").read_text()
    # Another name here, and a browser would fill in the first round's verdicts.
    assert 'const ROUND = "again"' in text
    shown = json.loads(text.split("const TRACES = ", 1)[1].split(";\n", 1)[0])
    rounds = "".join(row["trace_id"][0] for row in shown)
    assert sorted(rounds) == ["n"] * 9 + ["o"] * 14
    # Not one block after the other.
    assert "no" in rounds
    assert "on" in rounds


@pytest.mark.parametrize("verdict", [None, "", "maybe"])
def test_a_note_without_a_verdict_is_not_a_fail(tmp_path: Path, verdict: str | None) -> None:
    file = tmp_path / "labels.jsonl"
    file.write_text(json.dumps({"trace_id": "a", "verdict": verdict}) + "\n")
    with pytest.raises(ValueError, match="no verdict for a"):
        failure_tables.read_labels(file)
    file.write_text((json.dumps({"trace_id": "a", "verdict": "pass"}) + "\n") * 2)
    with pytest.raises(ValueError, match="labeled twice"):
        failure_tables.read_labels(file)
