"""The tables for written answers: when we say "no source found", and what was written."""

from __future__ import annotations

import json
from typing import Any

from preflight.eval.questions import EVALSETS, load_questions
from preflight.paths import REPO_ROOT
from scripts.tune_abstain import OUT

ANSWERS = REPO_ROOT / "results" / "answers"
OUTCOMES = {
    "answered": "Answered",
    "not_covered": "The writer said the passages don't answer it",
    "no_match": "No source found, so no model was asked",
    "declined": "Declined by the model",
    "over_budget": "Stopped by the spending cap",
    "failed": "Failed",
}

ROWS = (
    ("STELLA dev, used to set the threshold", "answerable_dev"),
    ("STELLA test, measured once", "answerable_test"),
)
STANDINS = (
    ("Stand-ins on our subjects", "covered"),
    ("Stand-ins on other subjects", "outside"),
)


def abstain_block() -> str:
    found: dict[str, Any] = json.loads(OUT.read_text())
    lines = ["| Questions | n | Refused | Share |", "|---|---|---|---|"]
    lines += [_row(label, found[key]) for label, key in ROWS]
    lines += [_row(label, found["standins"][key]) for label, key in STANDINS]
    sha = found["provenance"]["git_sha"][:7]
    return "\n".join([*lines, "", f"Threshold {found['threshold']}, commit `{sha}`."])


def load_answers(questions_from: str, config_id: str = "answer_v1") -> dict[str, Any]:
    """The latest batch for one file of questions, answered by one system."""
    batches = [json.loads(f.read_text()) for f in sorted(ANSWERS.glob("*.json"))]
    wanted = (questions_from, config_id)
    return [b for b in batches if (b["questions_from"], b["config"]["id"]) == wanted][-1]


def answers_block(questions_from: str) -> str:
    batch = load_answers(questions_from)
    s, support = batch["summary"], batch["summary"]["support"]
    lines = ["| Outcome | Questions |", "|---|---|"]
    lines += [f"| {OUTCOMES[k]} | {n} |" for k, n in s["outcomes"].items()]
    models = (batch["config"][role]["name"] for role in ("writer", "checker"))
    lines += [
        "",
        f"The {s['answers']} answers have {s['sentences']} sentences. The checking model called "
        f"{support['supported']} of them supported ({s['sentences_supported']:.0%}), and in "
        f"{s['answers_fully_supported']:.0%} of the answers every sentence was. {s['caveat']}",
        "",
        "Written by `{}`, checked by `{}`, ".format(*models)
        + f"${s['cost_usd']:.2f} in all, commit `{batch['provenance']['git_sha'][:7]}`.",
    ]
    return "\n".join(lines)


def groups_block(questions_from: str) -> str:
    """Outcomes by what the author of the questions expected. That is a guess, not a label."""
    expected = {q.question_id: q.expected for q in load_questions(EVALSETS / questions_from)}
    rows = load_answers(questions_from)["rows"]
    lines = ["| Outcome | " + " | ".join(label for label, _ in STANDINS) + " |", "|---|---|---|"]
    for outcome, name in OUTCOMES.items():
        found = [expected[r["question_id"]] for r in rows if r["outcome"] == outcome]
        if found:
            lines.append(f"| {name} | {' | '.join(str(found.count(k)) for _, k in STANDINS)} |")
    return "\n".join(lines)


def _row(label: str, counts: dict[str, Any]) -> str:
    return f"| {label} | {counts['questions']} | {counts['refused']} | {counts['share']:.1%} |"
