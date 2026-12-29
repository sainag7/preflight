"""When to say "no source found": the rule must be the one written down in EVAL.md."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from preflight.eval.questions import STANDINS, load_questions
from preflight.generate.abstain import confidence
from preflight.schemas import Candidate, RetrievalResult
from scripts.tune_abstain import answerable, refused, threshold


def _candidate(pid: str, reader: float, score: float = 1.0) -> Candidate:
    return Candidate(passage_id=pid, score=score, stage_scores={"bm25": 9.0, "rerank": reader})


def test_confidence_is_the_best_raw_reader_score_wherever_it_ranks() -> None:
    assert confidence([_candidate("a", -1.0), _candidate("b", 2.5)]) == 2.5
    assert confidence([]) == -math.inf


def test_the_threshold_is_rounded_down() -> None:
    assert threshold([1.29] * 20) == 1.2
    assert threshold([-1.21] * 20) == -1.3


def test_at_most_a_twentieth_of_answerable_questions_are_refused() -> None:
    scores = [n / 10 for n in range(100)]
    assert refused(scores, threshold(scores))["refused"] <= 5


def test_only_questions_we_could_answer_set_the_threshold() -> None:
    def result(query_id: str, right_at: int) -> RetrievalResult:
        found = [_candidate(f"p{n}", float(n), 1 - n / 100) for n in range(10)]
        found[right_at] = _candidate("right", 0.5, found[right_at].score)
        return RetrievalResult(query_id=query_id, candidates=found, timings_ms={}, config_id="x")

    right = {"in": "right", "out": "right"}
    # The eighth passage is the last one the writer sees.
    assert answerable([result("in", 7)], right) == [6.0]
    assert answerable([result("out", 8)], right) == []


def test_questions_from_people_keep_their_words_and_line_numbers(tmp_path: Path) -> None:
    path = tmp_path / "cat45.txt"
    path.write_text("Why did it tumble?\n\n  Is 5:1 enough?  \n")
    assert [(q.question_id, q.text, q.written_by) for q in load_questions(path)] == [
        ("cat45-001", "Why did it tumble?", "people"),
        ("cat45-003", "Is 5:1 enough?", "people"),
    ]
    path.write_text("Same?\nsame?\n")
    with pytest.raises(ValueError, match="twice"):
        load_questions(path)


def test_stand_ins_say_that_an_ai_wrote_them() -> None:
    found = load_questions(STANDINS)
    assert {q.written_by for q in found} == {"ai"}
    assert [sum(q.expected == k for q in found) for k in ("covered", "outside")] == [24, 16]
