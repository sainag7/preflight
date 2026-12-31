"""The least share of answer sentences that must be called supported. Sai set it (D-049).

CI can't ask a model anything, so this reads the committed answers. They must be complete and come
from the settings and prompts we have now, or an old good batch would hide a worse prompt.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from preflight.config import AnswerConfig
from preflight.eval.questions import EVALSETS, load_questions
from preflight.generate.answerer import version
from preflight.paths import REPO_ROOT
from scripts.answer_tables import ANSWERS
from scripts.failure_tables import SETS

FLOOR = 0.85
CONFIGS = REPO_ROOT / "configs" / "answers"
SEARCH = REPO_ROOT / "configs" / "product.yaml"
# The search settings that the committed answers used. `answer_version` doesn't cover search, so
# change this only together with new answers.
SEARCHED_WITH = "ff97395163b59bc0"
# An error or the spending cap ended these, so they say nothing about the answers.
UNFINISHED = {"failed", "over_budget"}


def load_batches() -> list[dict[str, Any]]:
    """Every committed batch, oldest first."""
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(ANSWERS.glob("*.json"))]


def load_configs() -> list[AnswerConfig]:
    return [AnswerConfig.from_yaml(f) for f in sorted(CONFIGS.glob("*.yaml"))]


def problem(config: AnswerConfig, batches: Sequence[Mapping[str, Any]]) -> str | None:
    """What is wrong with one system's saved answers, or None. The latest batch per file counts."""
    now = version(config)
    latest = {b["questions_from"]: b for b in batches if b["answer_version"] == now}
    if missing := sorted(set(SETS) - set(latest)):
        return f"{config.id}: no saved answers from the current settings for {', '.join(missing)}"
    for name, batch in latest.items():
        if batch["provenance"]["git_dirty"]:
            return f"{config.id}: {name} was answered by uncommitted code"
        if unfinished := sum(row["outcome"] in UNFINISHED for row in batch["rows"]):
            return f"{config.id}: {unfinished} questions in {name} have no finished result"
        if name in SETS and [row["question_id"] for row in batch["rows"]] != _questions(name):
            return f"{config.id}: {name} wasn't answered in full"
    # Apart, so that many good answers to other questions can't hide bad ones here.
    others = [name for name in latest if name not in SETS]
    for label, names in (("stand-ins", SETS), ("other questions", others)):
        # Counted from the verdicts, because the share in the summary is rounded.
        verdicts = [v for name in names for row in latest[name]["rows"] for v in row["support"]]
        supported = verdicts.count("supported")
        if names and (not verdicts or supported / len(verdicts) < FLOOR):
            return (
                f"{config.id}, {label}: {supported} of {len(verdicts)} sentences supported, "
                f"under {FLOOR:.0%}"
            )
    return None


def _questions(name: str) -> list[str]:
    return [q.question_id for q in load_questions(EVALSETS / name)]
