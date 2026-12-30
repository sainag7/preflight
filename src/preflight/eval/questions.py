"""Questions to ask the whole system, and who wrote them.

Who wrote a question decides what its result can be used for, so it travels with the question.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Literal

from preflight.data.stella import load_queries
from preflight.eval.splits import load_split
from preflight.paths import REPO_ROOT, SPLITS_DIR
from preflight.schemas import Contract

EVALSETS = REPO_ROOT / "data" / "evalsets"
STANDINS = EVALSETS / "standin_questions_v1.jsonl"


class Question(Contract):
    question_id: str
    text: str
    written_by: Literal["ai", "stella", "people"]
    # What the author had in mind, not a label.
    expected: Literal["covered", "outside"] | None = None


def load_questions(path: Path) -> list[Question]:
    """A .jsonl file of `Question`s, or a .txt file from people with one question per line."""
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    if path.suffix == ".txt":
        # Numbered by line, so a trace leads back to the exact line someone wrote.
        found = [
            Question(question_id=f"{path.stem}-{n:03d}", text=line, written_by="people")
            for n, line in enumerate(lines, start=1)
            if line
        ]
    else:
        found = [Question.model_validate_json(line) for line in lines if line]
    if len({q.question_id for q in found}) != len(found):
        raise ValueError(f"{path}: a question_id is used twice")
    if len({q.text.casefold() for q in found}) != len(found):
        raise ValueError(f"{path}: a question appears twice")
    return found


def sample_stella_dev(n: int, seed: int = 0) -> list[Question]:
    """Dev questions only, in other words than the source, which is closer to how people ask."""
    dev = set(load_split(SPLITS_DIR / "stella_split_v2.json").dev)
    pool = sorted(
        (q for q in load_queries() if q.query_id in dev and q.qtype == "TAQ"),
        key=lambda q: q.query_id,
    )
    return [
        Question(question_id=q.query_id, text=q.text, written_by="stella")
        for q in random.Random(seed).sample(pool, n)
    ]
