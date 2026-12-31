"""Count the failures that Sai labeled, by type.

The verdicts and notes are Sai's (labels/human/). An AI grouped the notes and Sai approved the types
(labels/prelabels/). Refusals aren't grouped by hand: the system's own outcome says which they are.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from preflight.eval.questions import EVALSETS, load_questions
from preflight.paths import REPO_ROOT
from scripts.answer_tables import ANSWERS

LABELS = REPO_ROOT / "labels" / "human" / "answers-2026-12-30.jsonl"
GROUPS = REPO_ROOT / "labels" / "prelabels" / "failure_types_v1.json"
SETS = ("standin_questions_v1.jsonl", "standin_questions_v2.jsonl")
TYPES = {
    "refused_covered": "No answer, on a subject we meant to cover",
    "refused_outside": "No answer, on a subject we didn't mean to cover",
    "missing_step": "Leaves out a step or explanation the reader needs",
    "one_project": "Tells what one project did, not what to do",
    "beside_the_question": "Answers something next to the question",
}


def read_labels(file: Path) -> list[dict[str, Any]]:
    """One verdict per result. The page also saves a note that has no verdict yet, and counting
    that as a fail would invent a label.
    """
    labels = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    if open_ := [x["trace_id"] for x in labels if x["verdict"] not in ("pass", "fail")]:
        raise ValueError(f"{file.name}: no verdict for {', '.join(open_)}")
    if len({x["trace_id"] for x in labels}) != len(labels):
        raise ValueError(f"{file.name}: a result is labeled twice")
    return labels


def load_labels() -> list[dict[str, Any]]:
    return read_labels(LABELS)


def load_groups() -> dict[str, Any]:
    return json.loads(GROUPS.read_text(encoding="utf-8"))


def load_results() -> dict[str, dict[str, Any]]:
    """Every committed answer by trace, so a label can only count for the answer that was read."""
    batches = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(ANSWERS.glob("*.json"))]
    return {row["trace_id"]: row for batch in batches for row in batch["rows"]}


def failure_types() -> dict[str, str]:
    """The type of each failed question."""
    grouped = {q: t for t, ids in load_groups()["types_of_failed_answers"].items() for q in ids}
    expected = {q.question_id: q.expected for s in SETS for q in load_questions(EVALSETS / s)}
    results = load_results()
    found: dict[str, str] = {}
    for label in load_labels():
        if label["verdict"] == "fail":
            question = label["question_id"]
            answered = results[label["trace_id"]]["outcome"] == "answered"
            found[question] = grouped[question] if answered else f"refused_{expected[question]}"
    return found


def failures_block() -> str:
    labels, found = load_labels(), failure_types()
    counts = {t: list(found.values()).count(t) for t in TYPES}
    lines = ["| What went wrong | Results |", "|---|---|"]
    lines += [f"| {TYPES[t]} | {n} |" for t, n in sorted(counts.items(), key=lambda item: -item[1])]
    asked = len(load_groups()["wanted_a_question_back_or_a_pointer"])
    refused = counts["refused_covered"] + counts["refused_outside"]
    passed = sum(label["verdict"] == "pass" for label in labels)
    note = (
        f"Of {len(labels)} results, {passed} passed and {len(found)} failed. In {asked} of the "
        f"{refused} notes on missing answers, the reader wanted a question back or a pointer to "
        "where to look."
    )
    return "\n".join([*lines, "", note])


def support_block() -> str:
    """Whether the checking model's verdicts say anything about Sai's."""
    results, verdicts = load_results(), {"pass": [0, 0], "fail": [0, 0]}
    for label in load_labels():
        row = results[label["trace_id"]]
        if row["outcome"] == "answered":
            verdicts[label["verdict"]][not _all_supported(row)] += 1
    lines = [
        "| Written answers | Every sentence called supported | At least one not |",
        "|---|---|---|",
    ]
    names = (("pass", "Passed"), ("fail", "Failed"))
    lines += [f"| {name} | {verdicts[k][0]} | {verdicts[k][1]} |" for k, name in names]
    return "\n".join(lines)


def _all_supported(row: Mapping[str, Any]) -> bool:
    return all(s == "supported" for s in row["support"])
