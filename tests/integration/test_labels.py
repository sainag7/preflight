"""Sai's labels stay as they came, and every failure is counted exactly once."""

from __future__ import annotations

import hashlib

from scripts import failure_tables as tables
from scripts import label_tables as rounds
from scripts.answer_tables import load_answers
from scripts.cat45_tables import CAT45, CAT45_LABELS
from scripts.failure_tables import read_labels
from scripts.phase6_tables import AFTER, BEFORE, answers_of


def test_the_labels_are_the_file_that_sai_saved():
    """Changing a verdict or a note here would put our words under Sai's name."""
    digest = hashlib.sha256(tables.LABELS.read_bytes()).hexdigest()
    assert digest == "6f52e5cda75072d9ffe9d4820d8b8a73bd0f626d9f891dfc5599c5dfd10a1d29"


def test_each_label_is_for_a_committed_answer():
    labels, results = tables.load_labels(), tables.load_results()
    assert len({label["trace_id"] for label in labels}) == len(labels) == 100
    assert all(
        results[label["trace_id"]]["question_id"] == label["question_id"] for label in labels
    )


def test_every_failure_has_one_type():
    failed = [x["question_id"] for x in tables.load_labels() if x["verdict"] == "fail"]
    found = tables.failure_types()
    assert sorted(found) == sorted(failed)
    assert set(found.values()) == set(tables.TYPES)
    groups = tables.load_groups()
    grouped = [q for ids in groups["types_of_failed_answers"].values() for q in ids]
    # Only failed answers are grouped by hand, and none of them twice.
    assert sorted(grouped) == sorted(q for q, t in found.items() if not t.startswith("refused"))
    wanted = groups["wanted_a_question_back_or_a_pointer"]
    assert len(set(wanted)) == len(wanted)
    assert all(found[q].startswith("refused") for q in wanted)


def test_the_second_round_is_the_file_that_sai_saved():
    digest = hashlib.sha256(rounds.SECOND.read_bytes()).hexdigest()
    assert digest == "48cfdc54c2042b144a9175038cf48dbaf2f519f3adb7f4c84832aca2c1642bde"


def test_the_labels_for_the_team_are_the_file_that_sai_saved():
    digest = hashlib.sha256(CAT45_LABELS.read_bytes()).hexdigest()
    assert digest == "612661f6a917f1df8ee5b43c25f9dcc96447eb3ac1508008372315ec11f34efc"
    # Each label is for the result that was published, and none is missing.
    rows = load_answers(CAT45, AFTER)["rows"]
    labeled = {x["trace_id"] for x in read_labels(CAT45_LABELS)}
    assert labeled == {row["trace_id"] for row in rows}


def test_the_second_round_is_the_planned_sample():
    """20 repeats, picked before anyone saw a second verdict, and the answers that were new."""
    outcomes = [outcome for outcome, _, _ in rounds.repeats()]
    assert (len(outcomes), outcomes.count("answered")) == (20, 14)
    before, after = answers_of(BEFORE), answers_of(AFTER)
    added = {q for q, r in after.items() if r["outcome"] == "answered" != before[q]["outcome"]}
    new, results = rounds.new_answers(), tables.load_results()
    assert set(new) == added
    # Each label is for the answer that the second search wrote, not for the earlier refusal.
    first = {x["trace_id"] for x in tables.load_labels()}
    for label in rounds.load_second():
        assert results[label["trace_id"]]["question_id"] == label["question_id"]
        if label["trace_id"] not in first:
            assert label["trace_id"] == after[label["question_id"]]["trace_id"]


def test_a_changed_mind_does_not_change_the_answer_key():
    """Only new answers may move the count, or the second round would edit the first (D-046)."""
    before, after = rounds.passed(BEFORE), rounds.passed(AFTER)
    first = {x["question_id"]: x["verdict"] == "pass" for x in tables.load_labels()}
    new = rounds.new_answers()
    assert before == first
    assert {q for q in before if before[q] != after[q]} == {q for q, ok in new.items() if ok}
