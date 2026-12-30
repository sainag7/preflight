"""Committed answers cover the questions they claim to, and say who wrote those questions."""

from __future__ import annotations

import json

import pytest

from preflight.eval.questions import EVALSETS, load_questions
from scripts.answer_tables import load_answers
from scripts.failure_tables import failure_types, load_results
from scripts.phase6_tables import REFUSALS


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


def test_the_diagnosis_covers_every_refusal_on_our_subjects():
    found = json.loads(REFUSALS.read_text())
    refused = {q for q, t in failure_types().items() if t == "refused_covered"}
    assert {r["question_id"] for r in found["rows"]} == refused
    assert found["provenance"]["git_dirty"] is False
    # Compared with the scores that the answers were refused on, not with a later search.
    before = {r["question_id"]: r for r in load_results().values()}
    for row in found["rows"]:
        assert row["confidence"] == before[row["question_id"]]["confidence"]
    batch = load_answers("standin_questions_v2.jsonl")
    assert found["corpus_revision"] == batch["corpus_revision"]
    assert found["threshold"] == batch["config"]["min_confidence"]
