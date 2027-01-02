"""Committed answers cover the questions they claim to, and say who wrote those questions."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from preflight.eval.judge import agreement
from preflight.eval.questions import EVALSETS, load_questions
from scripts.answer_tables import ANSWERS, load_answers
from scripts.cat45_tables import CAT45_LABELS
from scripts.failure_tables import failure_types, load_labels, load_results, read_labels
from scripts.label_tables import SECOND
from scripts.phase6_tables import (
    AFTER,
    BEFORE,
    REFUSALS,
    answers_of,
    chosen_judge,
    load_judge,
)

CAT45 = EVALSETS / "cat45_questions_v1.txt"


@pytest.mark.parametrize("name", ["standin_questions_v1.jsonl", "standin_questions_v2.jsonl"])
def test_every_stand_in_was_answered_once_from_committed_code(name: str):
    questions, batch = load_questions(EVALSETS / name), load_answers(name)
    assert [r["question_id"] for r in batch["rows"]] == [q.question_id for q in questions]
    assert batch["provenance"]["git_dirty"] is False
    # An AI wrote them, so they must never be counted as students' questions (D-044).
    assert {q.written_by for q in questions} == {"ai"}
    assert batch["summary"]["written_by"] == {"ai": len(questions)}


def test_the_teams_questions_are_kept_as_people_wrote_them():
    """Pinned, so nobody rewords one after seeing its answer (D-051)."""
    questions = load_questions(CAT45)
    assert (len(questions), {q.written_by for q in questions}) == (30, {"people"})
    assert hashlib.sha256(CAT45.read_bytes()).hexdigest() == (
        "9d12be133fa179da4cd06cc438afbe42133e74b64e25e9c18ac985b8983e0c8a"
    )


@pytest.mark.parametrize("config_id", [BEFORE, AFTER])
def test_every_question_from_the_team_was_answered(config_id: str):
    questions, batch = load_questions(CAT45), load_answers(CAT45.name, config_id)
    assert [r["question_id"] for r in batch["rows"]] == [q.question_id for q in questions]
    assert batch["provenance"]["git_dirty"] is False
    assert batch["summary"]["written_by"] == {"people": len(questions)}


def test_the_teams_two_runs_searched_the_same_collection():
    one, two = (load_answers(CAT45.name, c) for c in (BEFORE, AFTER))
    assert one["corpus_revision"] == two["corpus_revision"]


@pytest.mark.parametrize("file", sorted(ANSWERS.glob("*.json")), ids=lambda f: f.stem)
def test_every_summary_follows_from_its_rows(file: Path):
    batch = json.loads(file.read_text())
    rows, s = batch["rows"], batch["summary"]
    verdicts = Counter(v for r in rows for v in r["support"])
    assert s["outcomes"] == Counter(r["outcome"] for r in rows)
    assert (s["sentences"], s["support"]) == (verdicts.total(), verdicts)
    assert s["sentences_supported"] == round(verdicts["supported"] / verdicts.total(), 3)


def test_the_teams_second_search_changed_only_questions_without_an_answer():
    before, after = (load_answers(CAT45.name, c)["rows"] for c in (BEFORE, AFTER))
    for one, two in zip(before, after, strict=True):
        if one["outcome"] == "answered":
            assert (two["support"], "searched_for" in two) == (one["support"], False)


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
    before = answers_of(BEFORE)
    for row in found["rows"]:
        assert row["confidence"] == before[row["question_id"]]["confidence"]
    batch = load_answers("standin_questions_v2.jsonl")
    assert found["corpus_revision"] == batch["corpus_revision"]
    assert found["threshold"] == batch["config"]["min_confidence"]


def test_a_second_search_changed_only_questions_without_an_answer():
    """Otherwise the before and after would compare two sets of replies, not one change."""
    before, after = answers_of(BEFORE), answers_of(AFTER)
    assert list(before) == list(after)
    for question, row in before.items():
        if row["outcome"] == "answered":
            assert after[question]["support"] == row["support"]
            assert "searched_for" not in after[question]


def test_the_judge_was_scored_on_every_labeled_answer():
    results = load_results()
    labels = {x["trace_id"]: x["verdict"] for x in load_labels()}
    written = {t: v for t, v in labels.items() if results[t]["outcome"] == "answered"}
    runs = load_judge("dev")
    assert [r["version"] for r in runs] == ["v1", "v2", "v3"]
    for found in runs:
        assert {r["trace_id"]: r["sai"] for r in found["rows"]} == written
        pairs = [(r["sai"] == "pass", r["passes"]) for r in found["rows"]]
        assert agreement(pairs) == found["agreement"]
    assert chosen_judge()["version"] == "v1"


def test_the_judge_was_tested_once_on_every_new_answer():
    """New means labeled by Sai, and not among the answers that the prompts were built on."""
    (found,) = load_judge("test")
    results = load_results()
    dev = {
        x["question_id"] for x in load_labels() if results[x["trace_id"]]["outcome"] == "answered"
    }
    labels = [x for file in (SECOND, CAT45_LABELS) for x in read_labels(file)]
    new = {
        x["trace_id"]: x["verdict"]
        for x in labels
        if results[x["trace_id"]]["outcome"] == "answered" and x["question_id"] not in dev
    }
    assert {r["trace_id"]: r["sai"] for r in found["rows"]} == new
    assert found["version"] == chosen_judge()["version"]
    assert found["provenance"]["git_dirty"] is False
    pairs = [(r["sai"] == "pass", r["passes"]) for r in found["rows"]]
    assert agreement(pairs) == found["agreement"]
    assert found["labels"] == f"{SECOND.name}, {CAT45_LABELS.name}"
    assert found["model"] == chosen_judge()["model"]
