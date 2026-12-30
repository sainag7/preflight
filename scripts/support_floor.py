"""The least share of answer sentences that must be called supported. Sai set it (D-049).

CI can't ask a model anything, so this reads the committed answers. They must come from the settings
and prompts we have now, or an old good batch would hide a worse prompt.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from preflight.config import AnswerConfig
from preflight.generate.answerer import version
from preflight.paths import REPO_ROOT
from scripts.answer_tables import ANSWERS
from scripts.failure_tables import SETS

FLOOR = 0.85
CONFIGS = REPO_ROOT / "configs" / "answers"


def load_batches() -> list[dict[str, Any]]:
    """Every committed batch, oldest first."""
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(ANSWERS.glob("*.json"))]


def load_configs() -> list[AnswerConfig]:
    return [AnswerConfig.from_yaml(f) for f in sorted(CONFIGS.glob("*.yaml"))]


def problem(config: AnswerConfig, batches: Sequence[dict[str, Any]]) -> str | None:
    """What is wrong with one system's saved answers, or None. The latest batch per file counts."""
    now = version(config)
    latest = {b["questions_from"]: b["rows"] for b in batches if b["answer_version"] == now}
    if missing := sorted(set(SETS) - set(latest)):
        return f"{config.id}: no saved answers from the current settings for {', '.join(missing)}"
    # Counted from the verdicts, because the share in the summary is rounded.
    verdicts = [v for rows in latest.values() for row in rows for v in row["support"]]
    supported = verdicts.count("supported")
    if not verdicts or supported / len(verdicts) < FLOOR:
        return f"{config.id}: {supported} of {len(verdicts)} sentences supported, under {FLOOR:.0%}"
    return None
