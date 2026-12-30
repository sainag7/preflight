"""Sai's labels stay as they came, and every failure is counted exactly once."""

from __future__ import annotations

import hashlib

from scripts import failure_tables as tables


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
