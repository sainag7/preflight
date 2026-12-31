"""Sai's second round of labels: how steady the first round is, and whether the new answers help.

The first round stays the answer key. The second one never changes it (D-046).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from preflight.eval.stats import cohen_kappa, wilson
from preflight.paths import REPO_ROOT
from scripts.failure_tables import load_labels, load_results
from scripts.phase6_tables import AFTER, BEFORE, answers_of, expected_of

SECOND = REPO_ROOT / "labels" / "human" / "again-2026-12-31.jsonl"


def load_second() -> list[dict[str, Any]]:
    return [json.loads(line) for line in SECOND.read_text(encoding="utf-8").splitlines()]


def repeats() -> list[tuple[str, bool, bool]]:
    """(outcome, passed the first time, passed the second time) for each result labeled twice."""
    results, first = load_results(), {x["trace_id"]: x["verdict"] for x in load_labels()}
    return [
        (results[t]["outcome"], first[t] == "pass", x["verdict"] == "pass")
        for x in load_second()
        if (t := x["trace_id"]) in first
    ]


def new_answers() -> dict[str, bool]:
    """Whether Sai passed each answer that the second search added, by question."""
    first = {x["trace_id"] for x in load_labels()}
    new = [x for x in load_second() if x["trace_id"] not in first]
    return {x["question_id"]: x["verdict"] == "pass" for x in new}


def passed(config_id: str) -> dict[str, bool]:
    """Whether each stand-in question got an answer that Sai passed. Answers that both systems
    share were labeled once, in the first round, so they count the same for both.
    """
    first = {x["question_id"]: x["verdict"] == "pass" for x in load_labels()}
    new = new_answers() if config_id == AFTER else {}
    return {
        q: row["outcome"] == "answered" and (first | new)[q]
        for q, row in answers_of(config_id).items()
    }


def rounds_block() -> str:
    rows = repeats()
    written = [r for r in rows if r[0] == "answered"]
    lines = ["| Labeled twice | Same verdict | Cohen's kappa |", "|---|---|---|"]
    lines += [_round("All", rows), _round("Written answers only", written)]
    changed = [(a, b) for _, a, b in rows if a != b]
    to_fail = sum(a for a, _ in changed)
    return "\n".join(
        [
            *lines,
            "",
            f"Verdicts that changed: {to_fail} from pass to fail, and "
            f"{len(changed) - to_fail} from fail to pass.",
        ]
    )


def _round(name: str, rows: Sequence[tuple[str, bool, bool]]) -> str:
    pairs = [(a, b) for _, a, b in rows]
    kappa = cohen_kappa(pairs)
    cell = "none" if kappa is None else f"{kappa:.2f}"
    return f"| {name} | {_share(sum(a == b for a, b in pairs), len(pairs))} | {cell} |"


def passes_block() -> str:
    """The number the fix was made for: questions on our subjects with an answer that passes."""
    asked = [q for q, kind in expected_of().items() if kind == "covered"]
    before, after, new = passed(BEFORE), passed(AFTER), new_answers()
    lines = ["| Stand-ins on our subjects | One search | With a second search |", "|---|---|---|"]
    counts = [sum(system[q] for q in asked) for system in (before, after)]
    cells = " | ".join(f"{n} of {len(asked)} ({n / len(asked):.0%})" for n in counts)
    lines.append(f"| Got an answer that Sai passed | {cells} |")
    note = f"Of the new answers alone, Sai passed {_share(sum(new.values()), len(new))}."
    return "\n".join([*lines, "", note])


def _share(right: int, n: int) -> str:
    low, high = wilson(right, n)
    return f"{right} of {n}, {right / n:.0%} [{low:.0%}, {high:.0%}]"
