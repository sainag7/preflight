"""Committed answers cover the questions they claim to, and say who wrote those questions."""

from __future__ import annotations

import pytest

from preflight.eval.questions import EVALSETS, load_questions
from scripts.answer_tables import load_answers


@pytest.mark.parametrize("name", ["standin_questions_v1.jsonl", "standin_questions_v2.jsonl"])
def test_every_stand_in_was_answered_once_from_committed_code(name: str):
    questions, batch = load_questions(EVALSETS / name), load_answers(name)
    assert [r["question_id"] for r in batch["rows"]] == [q.question_id for q in questions]
    assert batch["provenance"]["git_dirty"] is False
    # An AI wrote them, so they must never be counted as students' questions (D-044).
    assert {q.written_by for q in questions} == {"ai"}
    assert batch["summary"]["written_by"] == {"ai": len(questions)}


def test_both_sets_were_answered_by_the_same_system():
    a, b = (load_answers(f"standin_questions_v{n}.jsonl") for n in (1, 2))
    for field in ("answer_version", "corpus_revision", "config"):
        assert a[field] == b[field]
