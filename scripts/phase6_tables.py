"""The tables for Phase 6: why questions were refused, what the fix changed, and the judge."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from typing import Any

from preflight.eval.questions import EVALSETS, load_questions
from preflight.paths import REPO_ROOT
from scripts.answer_tables import STANDINS, load_answers
from scripts.failure_tables import SETS

REFUSALS = REPO_ROOT / "results" / "diagnostics" / "refusals.json"
JUDGE = REPO_ROOT / "results" / "judge"
BEFORE, AFTER = "answer_v1", "second_try_v1"


def refusals_block() -> str:
    """The best score for each refused question, as asked and in NASA's words."""
    found: dict[str, Any] = json.loads(REFUSALS.read_text(encoding="utf-8"))
    rows, cut = found["rows"], found["threshold"]
    low = [r for r in rows if r["confidence"] < cut]
    lines = ["| Refused questions on our subjects | Questions |", "|---|---|"]
    lines += [
        f"| All | {len(rows)} |",
        f"| Best source scores higher in NASA's words | {sum(map(_higher, rows))} |",
        f"| Scored below the cut-off as asked | {len(low)} |",
        "| Of those, at or above it in NASA's words "
        f"| {sum(r['reworded_confidence'] >= cut for r in low)} |",
    ]
    sha = found["provenance"]["git_sha"][:7]
    return "\n".join([*lines, "", f"Cut-off {cut}, commit `{sha}`."])


def _higher(row: dict[str, Any]) -> bool:
    return row["reworded_confidence"] > row["confidence"]


def answers_of(config_id: str) -> dict[str, dict[str, Any]]:
    """Every stand-in question's row, by question."""
    rows = [row for s in SETS for row in load_answers(s, config_id)["rows"]]
    return {row["question_id"]: row for row in rows}


def expected_of() -> dict[str, str | None]:
    """Whether the author of each stand-in question meant us to cover it."""
    return {q.question_id: q.expected for s in SETS for q in load_questions(EVALSETS / s)}


def second_try_block() -> str:
    """One search against two, on the same questions."""
    before, after = answers_of(BEFORE), answers_of(AFTER)
    expected = expected_of()
    lines = ["| | One search | With a second search |", "|---|---|---|"]
    for name, kind in STANDINS:
        asked = [q for q, e in expected.items() if e == kind]
        counts = [sum(rows[q]["outcome"] == "answered" for q in asked) for rows in (before, after)]
        cells = " | ".join(f"{n} of {len(asked)} ({n / len(asked):.0%})" for n in counts)
        lines.append(f"| {name}: answered | {cells} |")
    cells = " | ".join(_supported(list(rows.values())) for rows in (before, after))
    lines.append(f"| Sentences the checking model called supported | {cells} |")
    new = [r for q, r in after.items() if before[q]["outcome"] != "answered"]
    cost = sum(load_answers(s, AFTER)["charged_usd"] for s in SETS)
    refused = len(new)
    new = [r for r in new if r["outcome"] == "answered"]
    return "\n".join(
        [
            *lines,
            "",
            f"In the {len(new)} new answers alone, {_supported(new)} sentences were called "
            f"supported. The second try cost ${cost:.2f} for {refused} refused questions.",
        ]
    )


def _supported(rows: Sequence[dict[str, Any]]) -> str:
    support = Counter(s for row in rows for s in row["support"])
    n = support.total()
    return f"{support['supported']} of {n} ({support['supported'] / n:.0%})"


def load_judge(split: str) -> list[dict[str, Any]]:
    return [json.loads(f.read_text()) for f in sorted(JUDGE.glob(f"*-{split}.json"))]


def chosen_judge() -> dict[str, Any]:
    """The rule from EVAL.md: the highest mean of TPR and TNR on dev, and the earliest if tied."""
    return max(load_judge("dev"), key=lambda run: run["agreement"]["balanced"])


def judge_block() -> str:
    chosen = chosen_judge()["version"]
    lines = ["| Prompt | TPR: Sai's fails it caught | TNR: Sai's passes it kept | Mean |"]
    lines.append("|---|---|---|---|")
    for run in load_judge("dev"):
        a, v = run["agreement"], run["version"]
        name = f"**{v}, chosen**" if v == chosen else v
        lines.append(f"| {name} | {_rate(a['tpr'])} | {_rate(a['tnr'])} | {a['balanced']:.3f} |")
    return "\n".join(lines)


def _rate(s: dict[str, Any]) -> str:
    return f"{s['right']} of {s['n']}, {s['value']:.0%} [{s['low']:.0%}, {s['high']:.0%}]"
